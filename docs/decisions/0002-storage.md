# Shared storage and local journal

Status: Accepted

## Context
Two caregivers need shared data and fast local interactions.

## Decision
Phase 2: use Firestore and Firebase Auth with Sign in with Apple on the
Spark free plan. Keep a thin on-device journal and App Group snapshot for
widgets and shortcuts. Say "Saved" only after a locally verified write. Keep
Android possible.

## Consequences
Design offline reconciliation and privacy before implementation. Phase 1A
shipped no backend.

## Prototype display preferences
Use SwiftUI `@AppStorage` with standard app `UserDefaults` for synthetic
appearance. Default to `system` on clean install. `light` and `dark` overrides
survive relaunch without a new dependency or backend. Decision only:
`App/ChangelogApp.swift` has no appearance preference on merged `main`.

Store only `system`, `light`, or `dark`; never store personal or production
data in this preference. Keep it in the SwiftUI app, outside Core and the
Phase 2 shared-storage path. Do not sync it or send it as telemetry.
