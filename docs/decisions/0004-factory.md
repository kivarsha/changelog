# Factory review and release

Status: Accepted

## Context
The owner directs product decisions while routine work should be automated.

## Decision
The owner approves plans rather than PRs. Each idea has one plan with
architecture/simplicity, design/accessibility, security/privacy and test
checklist reviews. A cross-family GPT, Gemini and Claude council is reserved
for one-way doors. Fully checked PRs auto-merge and merges enter batched
TestFlight releases, subject to independently verified security controls.

## Consequences
The automation stays disabled until its security invariants can be enforced.
The council is deferred until cross-family execution is verified.
