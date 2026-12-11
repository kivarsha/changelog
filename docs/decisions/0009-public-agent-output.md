# Public agent output and private inputs

Status: Accepted

## Context
Public agent branches can expose content before a privacy guard runs.

## Decision
Allow direct public agent pushes with bounded residual disclosure risk.
Agents have no secrets, real exports, private data or derived fixtures in
their environment, prompts or available inputs; use synthetic fixtures only.
Keep the firewall enabled with no additional hosts beyond build needs.
The planner ignores non-allowlisted authors. The denylist is available only
to trusted jobs that never execute PR code. Screen owner-authored inputs
privately before publication and scan public outputs as defense in depth.

## Alternatives
An isolated private staging and publication mechanism is rejected for now.
Revisit it if agents ever need private inputs.

## Consequences
Post-publication scanning cannot prevent prior exposure or guarantee the
absence of personal information. Auto-merge still requires trusted check
provenance, atomic base validation and control-plane protection.
Before enabling public pushes, verify the agent runtime, setup steps,
connectors, hosts and checkout credentials cannot access private inputs or
privileged credentials. Verify push capability is narrowly scoped to
factory-owned branches without bypassing branch protection. Untrusted branch
pushes must not trigger privileged workflows or release jobs.
