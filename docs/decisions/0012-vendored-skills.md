# Vendored agent skills

Status: Accepted

## Context
Agent firewall blocks runtime fetch. Skills must ship in repo. Pinning fixes
bytes, not trust. Dependabot does not track skills.

## Decision
Vendor skills under `.github/skills/<name>/` at a full-SHA pin. Day-1 cap: 8
skills. Each dir keeps upstream `LICENSE` (plus `NOTICE` for Apache-2.0).
`.github/skills/PROVENANCE.md` records source URL, path, SHA, license.
Never vendor scripts, symlinks or `allowed-tools`. Never vendor skills that
call a model provider or hosted service.

Bump procedure:
1. Read the whole new pinned tree: scripts, symlinks, links, `allowed-tools`,
   hidden Unicode.
2. Replace files with bytes at the new SHA; re-copy `LICENSE`/`NOTICE`.
3. Update the SHA in `PROVENANCE.md`.
4. Open a guardrail-change PR; fill the template section.

## Consequences
Skill updates are manual and reviewed. Extra skills beyond the cap need a new
decision. Skill text loads only on trigger; descriptions always load.
