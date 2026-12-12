# Generate the Xcode project

Status: Accepted

## Context
Review project configuration as text.

## Decision
Use XcodeGen with `project.yml`; do not commit generated `.xcodeproj` files.

## Consequences
Generate project with XcodeGen before building locally or in CI.
