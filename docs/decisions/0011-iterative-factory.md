# Iterative factory delivery

Status: Accepted

## Context
Factory needs working end-to-end loop before hardening, signing, shared
storage.

## Decision
First build a walking skeleton using synthetic inputs and no secrets
reachable by agents. It plans an idea, assigns the coding agent, runs CI,
merges an eligible green change and produces an unsigned simulator artifact.
The repository is already public by owner decision. A minimal ruleset requires
strict CI checks, but scope and privacy checks are deferred until the loop
works; this iteration is not the final security boundary.

Next, complete the outstanding privacy and hardening checks and introduce the
public ruleset. Use GitHub's strict checks and native auto-merge. The owner
subsequently chose automatic control-plane merges with the compensating
controls recorded in 0010; those controls are not yet enforced.

Signing and TestFlight follow public hardening; shared backend work follows
that.

## Consequences
Planner, agent assignment, merge, red-CI repair not yet verified end to end.
Public design still has unresolved check-provenance, head-binding,
grant-consumption risks described in threat model.
