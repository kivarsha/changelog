# Public repository privacy gate

Status: Accepted

## Context
Publish source without personal information.

## Decision
Keep the repository private until the owner confirms the privacy gate.
Use synthetic data only and apply the threat model before publication.

## Consequences
Automated screening reduces risk, cannot prevent all public disclosures.
Owner authorized publication before factory hardening after coordinator
reported scan of all refs, commits, issues and PRs: 15 commits, no
personal-term hits, noreply author emails. Repository made public
2026-12-11. See [ADR 0010](0010-control-plane.md) for remaining hardening
and verification.
