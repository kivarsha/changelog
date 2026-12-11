# Factory watchdog

Status: Accepted

## Context
Branches, pull requests and planned ideas can stall between factory jobs.

## Decision
Run a main-only watchdog every 30 minutes and on dispatch. Use the Actions
token; never read environment secrets or check out PR code. Open stale branch
drafts, request Copilot repair after two hours, and escalate persistent stalls
with at most one owner ping per rolling day. Dispatch the existing merger,
assignment and decision-reminder controllers; they retain their own gates.
Emit structured metric events for actions.

## Consequences
The watchdog can create PRs and comments and dispatch workflows. It cannot
merge directly, close work, or bypass the existing controllers. GitHub API
failures fail the run; unverified state is not treated as success.
