Changelog is a native iPhone app with a dependency-free domain core.
The planned backend is shared storage with a local journal and snapshot.
The software factory is gated automation; its controls are not yet enabled.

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

This is the intended process, not a claim that automation is implemented.
Threat-model requirements must be verified before privileged automation runs.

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

The intended merge policy requires all checks, a trusted scope/privacy gate
and no halt; all merged changes enter a batched TestFlight release. Until
the safeguards in the threat model are implemented and verified, autonomous
merge and release remain disabled. Signing and TestFlight are Phase 1B.
Control-plane changes require an owner-tap merge; no merger exists yet to
enforce that restriction.

Actions has a planned $50 monthly cap; AI and other usage need separate
limits. Escalate unresolved decisions, failed security gates, suspected
exposure and billing uncertainty to the owner. Never assume an alert is a
spending stop.
