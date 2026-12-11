# Public repository privacy gate

Status: Accepted

## Context
The source is intended to be public without personal information.

## Decision
Keep the repository private until the owner confirms the privacy gate.
Use synthetic data only and apply the threat model before publication.

## Consequences
Automated screening reduces risk but cannot prevent all public disclosures.
The owner authorized publication before factory hardening after the
coordinator reported a scan of all refs, commits, issues and PRs: 15 commits,
no personal-term hits and noreply author emails. The repository was made
public on 2026-12-11. The remaining hardening and verification are still open.
