#!/usr/bin/env bash
set -euo pipefail

# Run with owner credentials only after reviewing the commands and phase.
repo=kivarsha/changelog
api="repos/$repo"
phase="${1:-}"

case "$phase" in
  prepare)
    gh api --method PATCH "$api" -F has_wiki=false -F has_discussions=false --silent
    allowed_actions="$(gh api "$api/actions/permissions" --jq .allowed_actions)"
    gh api --method PUT "$api/actions/permissions" \
      -F enabled=true -f allowed_actions="$allowed_actions" -F sha_pinning_required=true --silent
    gh api --method PUT "$api/actions/permissions/workflow" \
      -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false --silent
    gh api --method PUT "$api/actions/permissions/fork-pr-contributor-approval" \
      -f approval_policy=all_external_contributors --silent
    if [[ "$(gh api "$api/actions/secrets" --jq .total_count)" != 0 ]]; then
      echo "Repository secrets exist; remove or migrate them manually before continuing." >&2
      exit 1
    fi
    environment="$(gh api --paginate "$api/environments" --jq '.environments[] | select(.name == "factory") | .name')"
    if [[ -z "$environment" ]]; then
      printf '%s\n' '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' |
        gh api --method PUT "$api/environments/factory" --input - --silent
    else
      gh api "$api/environments/factory" |
        jq -e '.deployment_branch_policy.custom_branch_policies == true and .deployment_branch_policy.protected_branches == false' >/dev/null
    fi
    policies="$(gh api --paginate --slurp "$api/environments/factory/deployment-branch-policies")"
    if ! jq -e '[.[].branch_policies[]] | length <= 1 and all(.[]; .name == "main" and .type == "branch")' \
      <<<"$policies" >/dev/null; then
      echo "Unexpected factory environment branch policies; review manually." >&2
      exit 1
    fi
    if [[ "$(jq '[.[].branch_policies[]] | length' <<<"$policies")" == 0 ]]; then
      gh api --method POST "$api/environments/factory/deployment-branch-policies" \
        -f name=main -f type=branch --silent
    fi
    echo "Before adding environment secrets, independently verify this branch policy is enforced on your plan."
    echo "Copilot workflow approval must remain enabled; verify it separately."
    ;;
  public)
    if [[ "$(gh api "$api" --jq .private)" != false ]]; then
      echo "This phase requires the owner to have made the repository public." >&2
      exit 1
    fi
    gh api --method PUT "$api/interaction-limits" \
      -f limit=collaborators_only -f expiry=six_months --silent
    printf '%s\n' '{"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}' |
      gh api --method PATCH "$api" --input - --silent
    gh api --method PUT "$api/vulnerability-alerts" --silent
    gh api --method PUT "$api/private-vulnerability-reporting" --silent
    gh api --method PATCH "$api/code-scanning/default-setup" -f state=configured --silent
    echo "Interaction limits expire after six months and need renewal."
    ;;
  rules)
    : "${FACTORY_APP_ID:?Set the verified factory App ID}"
    [[ "$FACTORY_APP_ID" =~ ^[0-9]+$ && "$FACTORY_APP_ID" != 0 ]] || {
      echo "App ID must be a positive number." >&2
      exit 1
    }
    if [[ "$(gh api "$api" --jq .private)" != false ]]; then
      echo "Verify ruleset availability before applying on a private repository." >&2
      exit 1
    fi
    actions_id="$(gh api apps/github-actions --jq .id)"
    if [[ "$FACTORY_APP_ID" == "$actions_id" ]]; then
      echo "The factory checks require the dedicated App, not GitHub Actions." >&2
      exit 1
    fi
    ruleset="$(gh api --paginate "$api/rulesets" --jq '.[] | select(.name == "factory-main") | .id')"
    if [[ "$ruleset" == *$'\n'* ]]; then
      echo "Multiple factory-main rulesets exist; resolve the ambiguity manually." >&2
      exit 1
    fi
    payload="$(jq -n --argjson ci "$actions_id" --argjson factory "$FACTORY_APP_ID" '{
        name: "factory-main", target: "branch", enforcement: "active", bypass_actors: [],
        conditions: {ref_name: {include: ["refs/heads/main"], exclude: []}},
        rules: [
          {type: "deletion"},
          {type: "non_fast_forward"},
          {type: "pull_request", parameters: {
            required_approving_review_count: 0, dismiss_stale_reviews_on_push: false,
            require_code_owner_review: false, require_last_push_approval: false,
            required_review_thread_resolution: false
          }},
          {type: "required_status_checks", parameters: {
            strict_required_status_checks_policy: true,
            required_status_checks: [
              {context: "ci-core", integration_id: $ci},
              {context: "ci-ios", integration_id: $ci},
              {context: "factory/plan-scope", integration_id: $factory},
              {context: "factory/privacy", integration_id: $factory}
            ]
          }}
        ]
      }')"
    if [[ -n "$ruleset" ]]; then
      printf '%s\n' "$payload" | gh api --method PUT "$api/rulesets/$ruleset" --input - --silent
    else
      printf '%s\n' "$payload" | gh api --method POST "$api/rulesets" --input - --silent
    fi
    echo "Rules installed; verify the issuers and check behavior independently before enabling any merger."
    ;;
  auto-merge)
    if [[ "$(gh api "$api" --jq .private)" != false ]]; then
      echo "Auto-merge is reserved for the public repository after the safety gates pass." >&2
      exit 1
    fi
    gh api --method PATCH "$api" -F allow_auto_merge=true --silent
    echo "Auto-merge is available; individual PRs still require the protected factory workflow."
    ;;
  final)
    echo "This separate step is intentionally manual: only after proving PR jobs secretless," >&2
    echo "disable Copilot's Require approval for workflow runs in repository settings." >&2
    exit 1
    ;;
  *)
    echo "Usage: bash scripts/repo-settings/apply.sh {prepare|public|rules|auto-merge|final}" >&2
    echo "Never changes visibility or disables Copilot workflow approval." >&2
    exit 2
    ;;
esac
