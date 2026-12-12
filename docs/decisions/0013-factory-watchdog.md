# Factory watchdog

Status: Accepted

## Context
Branches, pull requests and planned ideas can stall between factory jobs.

## Decision
Run a main-only watchdog every 30 minutes and on dispatch. Use the Actions
token; never read environment secrets or check out PR code. Report stale
branches and red or draft PRs in one rolling issue. A branch is reported
after 30 minutes observed at the same head; commit dates do not prove branch
age. Ping the owner at most
once per rolling day when a reported stall persists for two hours. Dispatch
the existing merger, assignment and decision-reminder controllers; they retain
their own gates. Before updating a PR branch, re-read the open PR targeting
main. Require a trusted author, same-repository head, unchanged SHA, neither
`factory:halt` nor `factory:parked`, and GitHub reporting `mergeable: true`
and `mergeable_state: behind`. Record each attempt before requesting the
update with `expected_head_sha`. Do not retry a rejected write in the same run.

## Consequences
The watchdog cannot create PRs, merge, close work, or bypass existing
controllers. Automated repair requires a separately verified agent trigger.
GitHub API failures fail the run; unverified state is not treated as success.
The watchdog job needs pull request and contents write access to update the
head branch. Required checks still apply; GitHub may require approval for
workflow runs triggered by the Actions token.
An owner-dispatched probe may mention Copilot only on a marked, halted,
owner-authored synthetic draft. Remove the probe after the live test.
