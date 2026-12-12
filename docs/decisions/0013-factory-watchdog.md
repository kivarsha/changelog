# Factory watchdog

Status: Accepted

## Context
Branches, PRs and planned ideas can stall between jobs.

## Decision
Run a main-only watchdog every 30 minutes and on dispatch. The reporting job
uses the Actions token; it never reads environment secrets or checks out PR code.
Report stale branches and red or draft PRs in one rolling issue. Report a
branch after 30 minutes observed at the same head; commit dates do not prove
branch age. Ping owner at most once per rolling day when a reported stall
persists for two hours. Dispatch merger, assignment and decision-reminder
controllers. Keep their gates. Emit structured metric events for actions.

CI completion also triggers the watchdog. It uses `main` and live repository
state, not the CI run's code or artifacts. One watchdog runs at a time.
Skip reconciliation if it succeeded less than 25 minutes ago, regardless of
trigger. Non-scheduled runs warn and emit `schedule_missing_24h` if no watchdog
cron run appeared in the past 24 hours. Without cron or CI activity, the
watchdog cannot detect its own silence.

Only the separate `update_behind` job uses `factory-write`. It runs on the
regular schedule and dispatch, not CI completion. Update at most
one armed, non-draft PR per sweep. Re-read the PR before writing: require an
eligible author, an open same-repository head targeting `main`, unchanged
SHA, no halt or park, and `mergeable: true` with `mergeable_state: behind`.
Send the expected head SHA with the update. The App write starts normal PR
checks; branch protection still controls the merge. If minting fails, retry
once. If neither attempt yields a token, skip the update and flag the run in
the rolling watchdog issue. Never update with the Actions token.

The separate `nudge` job runs on CI completion, regular schedule or dispatch from `main`
when assignment is enabled. It uses the owner's assignment credential only
in `factory-assign` for the comment POST. Use the read-only workflow token for
PR state and check runs. Recheck the open, same-repository Copilot PR and expected
head before posting. Require a conflict or a failed required check and no
active Copilot session. Send fixed text once per head, at most twice per PR.
Report unresolved PRs at the limit without pinging the owner.

Check `factory:parked` issues daily. Verify one unedited bot notice bound
to the current parking event (format in `AGENTS.md`). Remove only the parked
label when the dependency is completed or the specified decision is answered.
Skip halted issues. Only the owner clears a halt.

## Consequences
The watchdog cannot create PRs, merge, close work, or bypass existing
controllers. The owner PAT mention starts repair; it grants no merge authority.
GitHub API failures fail the run; unverified state is not treated as success.
An owner-dispatched probe may mention Copilot only on a marked, halted,
owner-authored synthetic draft. No App-token wake probe is required. Revisit
the PAT if GitHub supports Copilot mentions from bot accounts.

[#63](https://github.com/kivarsha/changelog/issues/63#issuecomment-7647273500)
verified `update_behind` started `CI` and `CI iOS` via `pull_request` on the
new head of #58.
