# Control-plane merge policy

Status: Accepted; updated by owner decision

## Context
Automated changes to factory enforcement need independent safeguards.

## Decision
Control-plane changes auto-merge under the same required checks as other PRs.
The next hardening iteration adds an approved narrow-scope plan, trusted
privacy and workflow-invariant checks, and an App-issued cross-family review
that blocks on Blocker findings. After two unsuccessful review rounds, the
factory escalates a decision. A guardrail change is summarized to the owner
after merge and in the weekly digest. The `factory:halt` kill switch remains.
Rulesets, repository settings and environment secrets remain outside agents'
reach and require owner credentials.

## Consequences
The owner accepts the residual risk that an agent could weaken an in-repo
guard for future PRs. These compensating controls are intended for iteration
2 and are not yet enforced. Iteration 1 relies on strict CI and is an accepted,
time-boxed gap.
