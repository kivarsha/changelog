Changelog is a native iPhone app with a dependency-free domain core.
The planned backend is shared storage with a local journal and snapshot.
The public factory starts with a CI-gated walking skeleton.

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
an unsigned simulator build. Native auto-merge uses the workflow token and the
strict CI ruleset. A live synthetic routine idea and a synthetic decision idea
each received a planner comment; the latter also received the brief. The
inference token was excluded from the gh-aw agent container. Assignment remains
disabled while its token is a canary, so the complete idea-to-merged-build loop
and phone-push delivery are not yet verified.
The simulator artifact is not a signed device build or a TestFlight release.
Merges made with the workflow token may not trigger a push workflow, so a
six-hour sweep builds the latest unbuilt `main` revision. Intermediate merges
can be batched into that artifact.

The later public factory requires trusted scope/privacy gates and an independent
cross-family review for control-plane changes. These controls are not yet
implemented or verified. Signing and TestFlight follow public hardening.

Dependabot groups action and Swift patch/minor updates, waits seven days for
cooldown, and limits each ecosystem to three open update PRs. Generated gh-aw
lock files are excluded; their pins change only through a pinned gh-aw
recompile. Patch/minor Dependabot PRs become auto-merge eligible after triage
and all required checks. Other majors stay blocked until Copilot is assigned
and reports its release-note review; Firebase SDK majors require an owner
decision. Assignment remains disabled until its environment PAT passes the
separate isolation check.

Consequential decisions are intended to reach the owner in a brief on the idea
issue, assigned and mentioning `@kivarsha`. The owner replies `/decide A`,
`/decide B`, `/decide C` or `/approve`. One unanswered reminder follows after
48 hours; one-way doors never proceed on silence. Parked briefs lead the weekly
digest. Guardrail changes, halts, generic privacy hits and repeated unrepairable
CI failures also mention the owner; routine work stays silent. These
escalation paths remain partially implemented. A synthetic brief was posted;
the phone-push delivery awaits owner confirmation.
The reminder exists in the candidate workflow; processing owner replies,
the weekly digest and the other escalation triggers are not yet verified.
Conflicting valid owner replies block assignment; remove the superseded reply
before retrying. The single reminder also explains how to resolve conflicts;
there is no second notification if a conflict appears later. If plan
verification fails, the workflow removes its own unverified plan comment. An
allowlisted author can add a label to retry planning, but a prior decision
brief blocks replanning to prevent an old reply authorizing a new plan. In
that case, use a new issue. This recovery still needs an end-to-end test.

Actions has a planned $50 monthly cap; AI and other usage need separate
limits. Escalate unresolved decisions, failed security gates, suspected
exposure and billing uncertainty to the owner. Never assume an alert is a
spending stop.
