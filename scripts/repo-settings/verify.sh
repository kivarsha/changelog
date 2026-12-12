#!/usr/bin/env bash
set -euo pipefail

api=repos/kivarsha/changelog
echo "Expected: Wiki and Discussions disabled; visibility remains an owner decision."
gh api "$api" --jq '{private, has_wiki, has_discussions, allow_auto_merge, security_and_analysis}'
echo "Expected: Actions enabled and full-SHA action pinning required."
gh api "$api/actions/permissions"
echo "Expected: read-only default token; Actions cannot approve PRs."
gh api "$api/actions/permissions/workflow"
echo "Expected: all external fork contributors require workflow approval."
gh api "$api/actions/permissions/fork-pr-contributor-approval"
echo "Expected: zero repository-level secrets."
gh api "$api/actions/secrets" --jq '{total_count}'
echo "Expected: factory, factory-assign and factory-write restricted to main; confirm enforcement on the current plan."
for environment in factory factory-assign factory-write; do
  gh api "$api/environments/$environment" --jq '{name, deployment_branch_policy}'
  gh api --paginate "$api/environments/$environment/deployment-branch-policies" --jq '{branch_policies}'
done
echo "Expected: Copilot workflow approval disabled; agent PR jobs have no secrets and firewall remains on."
gh api "$api/copilot/cloud-agent/configuration" \
  --jq '{require_actions_workflow_approval, is_firewall_enabled}'
echo "Expected: collaborators-only interactions, six-month limit expiring 2027-06-11 unless renewed."
gh api "$api/interaction-limits"
echo "Expected after rules phase: active factory-main, no bypass, strict checks; CI from Actions, factory checks from the factory App."
ruleset="$(gh api --paginate "$api/rulesets" --jq '.[] | select(.name == "factory-main") | .id')"
if [[ -n "$ruleset" && "$ruleset" != *$'\n'* ]]; then
  gh api "$api/rulesets/$ruleset" --jq '{id, name, enforcement, bypass_actors, conditions, rules}'
else
  echo "factory-main ruleset absent or ambiguous"
fi
echo "Expected after public flip: private vulnerability reporting and Dependabot alerts enabled."
gh api "$api/private-vulnerability-reporting"
gh api --method GET "$api/vulnerability-alerts" --silent &&
  echo "Dependabot alerts enabled" || echo "Dependabot alerts unavailable or disabled"
echo "Expected after public flip: CodeQL default setup configured."
gh api "$api/code-scanning/default-setup"
