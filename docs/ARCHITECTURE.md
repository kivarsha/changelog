Changelog is a native iPhone app with a dependency-free domain core.
The planned backend is shared storage with a local journal and snapshot.
The public factory starts with a CI-gated walking skeleton.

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

The app and Core exist as a skeleton; storage, sync and extensions are future
work. The cloud boundary is replaceable so another client remains possible.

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

This is the intended process, not a claim that the entire loop works. The
first iteration uses synthetic inputs and has strict CI checks but no
enforced scope or privacy checks.

## Invariants

- Core imports no UI, storage or backend frameworks and has zero dependencies.
- UI reports a save only after a locally verified write.
- Shared state for widgets and shortcuts is a local App Group snapshot.
- Data stays private; examples and tests use synthetic data.
- Accepted ADRs bind changes unless superseded by a decision.

## How the factory works

Each idea gets one architecture/simplicity, design/accessibility,
security/privacy and test checklist review. The owner approves plans or
decides consequential options, not routine PRs. One-way doors need a
cross-family council when verified tooling supports it.

The walking skeleton aims to plan, implement, test, merge and produce
an unsigned simulator build. Native auto-merge uses the factory App and the
strict CI ruleset; the planner and end-to-end loop are not yet verified.
The simulator artifact is not a signed device build or a TestFlight release.

The later public factory requires strict checks, trusted scope/privacy gates,
and an owner tap for control-plane changes. Those controls are not yet
implemented or verified. Signing and TestFlight follow the public hardening
iteration.

Actions has a planned $50 monthly cap; AI and other usage need separate
limits. Escalate unresolved decisions, failed security gates, suspected
exposure and billing uncertainty to the owner. Never assume an alert is a
spending stop.
