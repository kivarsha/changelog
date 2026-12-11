# Iterative factory delivery

Status: Accepted

## Context
The factory needs a working end-to-end loop before hardening, signing and
shared storage are added.

## Decision
First build a walking skeleton using synthetic inputs and no secrets
reachable by agents. It plans an idea, assigns the coding agent, runs CI,
merges an eligible green change and produces an unsigned simulator artifact.
The repository is already public by owner decision. A minimal ruleset requires
strict CI checks, but scope and privacy checks are deferred until the loop
works; this iteration is not the final security boundary.

Next, complete the outstanding privacy and hardening checks and introduce the
public ruleset. Use GitHub's strict checks and native auto-merge. The intended
control-plane owner tap is an `owner-merge`
label applied by the owner after the relevant head revision, with a
plain-language guardrail summary in the PR. This supersedes the manual
merge-button decision in 0010. Do not treat the label timestamp alone as
proof that the owner approved the current head.

Signing and TestFlight follow public hardening; shared backend work follows
that.

## Consequences
The planner, agent assignment, merge and red-CI repair are not yet verified
end to end. The public design still has unresolved check-provenance,
head-binding and grant-consumption risks described in the threat model.
