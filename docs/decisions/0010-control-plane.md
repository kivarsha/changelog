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
or consume run artifacts. The merger sweeps all open PRs targeting `main` on
`CI` or `CI iOS` completion, manual dispatch, or schedule. It verifies each
live head so replacing a pending run does not lose work for another PR.
CI rejects any workflow that declares `pull_request_target`; GitHub's
default public-repo policy blocks that event at startup.

The merger's `enable` job uses a short-lived installation token from
`factory-write` for readiness and native auto-merge. The App has no bypass.
Its merges can trigger `push` workflows on `main`. After the first verified
App merge, migrate eligible requests armed by `github-actions[bot]` one at
a time. Mint failure warns and falls back to `github.token`; merges made
with that token may not start downstream workflows.

The watchdog's `nudge` job may use `GH_AW_AGENT_TOKEN` in `factory-assign`
to post a fixed, head-bound repair request as the owner. Bot-authored
mentions do not wake Copilot. The job runs inline from `main`, with no
checkout, artifact download, or PR code execution. The rolling report
continues to use the Actions token.

## Consequences
Owner accepts residual risk: agent could weaken in-repo guard for future
PRs. Compensating controls intended for iteration 2, not yet enforced.
Iteration 1 relies on strict CI; accepted, time-boxed gap. Trigger migration
avoids public-repository `pull_request_target` startup failure; artifact and
API data remain untrusted, privileged jobs must not execute either.
