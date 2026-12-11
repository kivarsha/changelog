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
Offline reconciliation and privacy need explicit design before implementation.
No backend is implemented in Phase 1A.
