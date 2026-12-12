# Factory watchdog

Status: Accepted

## Context
Branches, pull requests and planned ideas can stall between factory jobs.

## Decision
Run a main-only watchdog every 30 minutes and on dispatch. The reporting job
uses the Actions token; it never reads environment secrets or checks out PR code. Report stale
branches and red or draft PRs in one rolling issue. A branch is reported
after 30 minutes observed at the same head; commit dates do not prove branch
age. Ping the owner at most
once per rolling day when a reported stall persists for two hours. Dispatch
the existing merger, assignment and decision-reminder controllers; they retain
their own gates. Emit structured metric events for actions.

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
checks; branch protection still controls the merge. On mint failure, warn
and use the Actions token. Flag fallback in the rolling watchdog issue
because downstream CI may not start.

Check `factory:parked` issues daily. Verify one unedited bot notice bound
to the current parking event (format in `AGENTS.md`). Remove only the parked
label when the dependency is completed or the specified decision is answered.
Skip halted issues. Only the owner clears a halt.

## Consequences
The watchdog cannot create PRs, merge, close work, or bypass existing
controllers. Automated repair requires a separately verified agent trigger.
GitHub API failures fail the run; unverified state is not treated as success.
An owner-dispatched probe may mention Copilot only on a marked, halted,
owner-authored synthetic draft. Remove the probe after the live test.
