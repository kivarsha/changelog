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
A walking skeleton precedes the full safeguards. The owner made the
repository public after the scan recorded in 0003. The skeleton uses
synthetic inputs and no agent-accessible secrets; its merge policy is not
enforced by rulesets. The factory must meet the remaining threat-model gates
before relying on its controls. The council is deferred until cross-family
execution is verified.
