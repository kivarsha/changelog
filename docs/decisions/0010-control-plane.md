# Control-plane merge policy

Status: Superseded by [0011](0011-iterative-factory.md)

## Context
Automated changes to factory enforcement need independent human oversight.

## Decision
The owner merges control-plane changes manually. The merger must refuse PRs
that change the merger, plan-scope or privacy guards, invariant checks,
rulesets, settings scripts or their configuration. Other eligible changes
continue through the approved-plan automatic merge policy. A control-plane PR
includes a short plain-language summary of its guardrail changes.

## Consequences
The owner can approve a control-plane change from GitHub Mobile. Until the
merger and its routing are implemented and verified, this policy is not
automatically enforced and autonomous merging remains disabled.
