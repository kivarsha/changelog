Changelog = native iPhone app, dependency-free domain core.
Planned backend: shared storage, local journal + snapshot.
Public factory starts with CI-gated walking skeleton.

CodeQL's default setup remains active. A separate Swift shadow workflow
uses Xcode 26 and a manual app build with uploads disabled; verify extraction
of both `App/` and `Packages/Core` before changing the default setup.

## App containers

```mermaid
flowchart LR
    Person[Caregiver] --> App[SwiftUI app]
    App --> Core[Core package]
    App -. future .-> Journal[Local journal]
    Journal -. future .-> Snapshot[App Group snapshot]
    Snapshot -. future .-> Widget[Widgets and shortcuts]
    Journal -. future .-> Cloud[Firebase Auth and Firestore]
```

App + Core exist as skeleton; storage, sync, extensions = future work. Cloud
boundary replaceable → another client stays possible.

## Factory

```mermaid
flowchart LR
    Idea[Idea] --> Plan[Multi-lens plan]
    Plan --> Decision[Owner decision when needed]
    Decision --> Change[Agent change]
    Change --> Gates[Independent security and CI gates]
    Gates --> Merge[Conditional merge]
    Merge --> Release[Batched TestFlight]
```

Intended process, not claim whole loop works. First iteration: synthetic
inputs, strict CI checks, no enforced scope or privacy checks.

## Invariants

- Core imports no UI, storage or backend frameworks and has zero dependencies.
- UI reports a save only after a locally verified write.
- Shared state for widgets and shortcuts is a local App Group snapshot.
- Data stays private; examples and tests use synthetic data.
- Accepted ADRs bind changes unless superseded by a decision.

## How the factory works

Each idea gets one architecture/simplicity, design/accessibility,
security/privacy and test checklist review. Owner approves plans or decides
consequential options, not routine PRs. One-way doors need cross-family
council when verified tooling supports it.

Walking skeleton aims: plan, implement, test, merge, produce unsigned
simulator build. Native auto-merge uses the factory App and the strict CI
ruleset. The watchdog uses the same App to update one armed, behind PR per run.
Live synthetic routine idea and synthetic decision idea each got planner
comment; latter also got brief. Inference token excluded from gh-aw agent
container. Assignment stays disabled while its token is a canary → full
idea-to-merged-build loop and phone-push delivery not yet verified.
Simulator artifact is not signed device build or TestFlight release.
Merges made with the fallback workflow token may not trigger push workflows, so the six-hour
sweep builds latest unbuilt `main` revision. Intermediate merges can batch
into that artifact.

Later public factory requires trusted scope/privacy gates and independent
cross-family review for control-plane changes. Not yet implemented or
verified. Signing and TestFlight follow public hardening.

Dependabot groups action and Swift patch/minor updates, waits seven days
cooldown, limits each ecosystem to three open update PRs. Generated gh-aw
lock files excluded; their pins change only via pinned gh-aw recompile.
Patch/minor Dependabot PRs become auto-merge eligible after triage and all
required checks. Other majors stay blocked until Copilot assigned and reports
release-note review; Firebase SDK majors need owner decision. Assignment stays
disabled until its environment PAT passes separate isolation check.

Consequential decisions intended to reach owner in brief on idea issue,
assigned and mentioning `@kivarsha`. Owner replies `/decide A`, `/decide B`,
`/decide C` or `/approve`. One unanswered reminder after 48 hours; one-way
doors never proceed on silence. Parked briefs lead weekly digest. Guardrail
changes, halts, generic privacy hits, repeated unrepairable CI failures also
mention owner; routine work silent. Escalation paths partially implemented.
Synthetic brief posted; phone-push delivery awaits owner confirmation.
Reminder exists in candidate workflow; owner-reply processing, weekly digest,
other escalation triggers not yet verified.
`decision:made` records an answer. Assignment re-reads the issue, comments
and edit state before assigning; neither that label nor unparking grants approval.
Conflicting valid owner replies block assignment; remove superseded reply
before retry. Single reminder also explains conflict resolution; no second
notification if conflict appears later. If plan verification fails, workflow
removes its own unverified plan comment. Allowlisted author can add label to
retry planning, but prior decision brief blocks replanning, so old reply
cannot authorize new plan. Then use new issue. Recovery still needs
end-to-end test.

The factory records six daily Actions metrics in one numeric ledger comment
per ISO week on the controls issue. Runs are grouped by UTC creation day.
It counts startup failures on `main`, red push CI on `main`, and distinct PR
heads with a failed required job. Job durations for observed PR SHAs and
the planner are split by Linux/macOS (minutes, not billing). macOS queue
wait measures the median minutes from job creation to start. Missing
observations stay unknown.

On Mondays a deterministic retro reads the previous week's ledger. Repeated
failures or queue delays can produce `factory:improve` issues with a baseline,
target and measurement window. At most three in seven days and three open;
unknown quota stops publication. The owner submits selected ideas through
the normal planner and assignment checks. Speed-only proposals need no
extra brief. A proposal to lower rigor requires an owner decision; the
current templates never propose weakening a check. No model, assignment
credential, PR checkout or run artifact is used. The digest contains owner
steps only; `factory:halt` on the controls issue pauses collection and filing.

Actions has planned $50 monthly cap; AI and other usage need separate limits.
Escalate unresolved decisions, failed security gates, suspected exposure,
billing uncertainty to owner. Never assume alert is spending stop.
