#!/usr/bin/env bash
set -euo pipefail

[[ "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_REPOSITORY:-}" == kivarsha/changelog ]]
api="repos/kivarsha/changelog/issues"
marker='<!-- factory-check-setup:v1 -->'
body="$(cat "$(dirname "$0")/check-setup.txt")"
body="$marker"$'\n\n'"$body"

# Only update this workflow's marked bot comment. Never edit the owner’s issue.
matches="$(gh api --paginate --slurp "$api/7/comments?per_page=100" |
  jq -ce --arg marker "$marker" '[.[][] | select(
    .user.id == 41898282 and .user.login == "github-actions[bot]" and
    (.body | startswith($marker + "\n"))
  ) | {id, body}]')"
case "$(jq length <<<"$matches")" in
  0) gh api --method POST "$api/7/comments" -f body="$body" --silent ;;
  1)
    if ! jq -e --arg body "$body" '.[0].body == $body' <<<"$matches" >/dev/null; then
      id="$(jq -er '.[0].id | select(type == "number" and . > 0)' <<<"$matches")"
      gh api --method PATCH "$api/comments/$id" -f body="$body" --silent
    fi ;;
  *) echo "Multiple marked setup comments. No changes made." >&2; exit 1 ;;
esac
