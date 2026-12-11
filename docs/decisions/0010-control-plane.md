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
Privileged automation uses `workflow_run` after CI, `issue_comment` where a
decision is needed, and scheduled reconciliation. These workflows run from
`main`, read live PR state through GitHub's API, and do not check out PR code
or consume run artifacts. If `workflow_run.pull_requests` is empty, resolve
open PRs by the run's head SHA and verify each live head. CI rejects any
workflow that declares `pull_request_target`; GitHub's default public-repo
policy blocks that event at startup.

## Consequences
The owner accepts the residual risk that an agent could weaken an in-repo
guard for future PRs. These compensating controls are intended for iteration
2 and are not yet enforced. Iteration 1 relies on strict CI and is an accepted,
time-boxed gap. The trigger migration avoids the public-repository
`pull_request_target` startup failure; artifact and API data remain untrusted,
and privileged jobs must not execute either.
