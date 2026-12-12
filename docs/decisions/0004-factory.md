# Factory review and release

Status: Accepted

## Context
Owner directs product decisions. Factory handles routine work.

## Decision
The owner approves plans rather than PRs. Each idea has one plan with
architecture/simplicity, design/accessibility, security/privacy and test
checklist reviews. A cross-family GPT, Gemini and Claude council is reserved
for one-way doors. Fully checked PRs auto-merge and merges enter batched
TestFlight releases, subject to independently verified security controls.

## Consequences
Walking skeleton preceded full safeguards. Owner made repository public
after scan recorded in 0003. Initial skeleton used synthetic inputs and no
agent-accessible secrets; rulesets did not enforce its merge policy. See
[ADR 0011](0011-iterative-factory.md) for later rollout and remaining gates.
Factory must meet remaining threat-model gates before relying on its controls.
Council deferred until cross-family execution verified.
