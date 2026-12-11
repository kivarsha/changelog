# Generate the Xcode project

Status: Accepted

## Context
Project configuration should be reviewable as text.

## Decision
Use XcodeGen with `project.yml`; do not commit generated `.xcodeproj` files.

## Consequences
Development and CI need XcodeGen before building the app.
