# Shared storage and local journal

Status: Accepted

## Context
Two caregivers need shared data and fast local interactions.

## Decision
In Phase 2 use Firestore and Firebase Auth with Sign in with Apple on the
Spark free plan. Keep a thin on-device journal and App Group snapshot for
widgets and shortcuts. Say "Saved" only after a locally verified write.
Keep Android possible.

## Consequences
Offline reconciliation, privacy need explicit design before implementation.
No backend implemented in Phase 1A.

## Prototype display preferences
Use SwiftUI `@AppStorage` with the app’s standard `UserDefaults` for the
synthetic appearance choice. Default to `system` on a clean install. Unlike
in-memory state, a `light` or `dark` override survives app relaunch without
a new dependency or backend.

Store only `system`, `light`, or `dark`; never store personal or production
data in this preference. Keep it in the SwiftUI app, outside Core and the
Phase 2 shared-storage path. Do not sync it or send it as telemetry.
