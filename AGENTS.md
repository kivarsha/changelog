# Agent guide

## Map

- `App/`: SwiftUI entry point.
- `Packages/Core/`: dependency-free domain package.
- `docs/PRODUCT.md`: product scope and UX principles.
- `docs/ARCHITECTURE.md`: boundaries and factory overview.
- `docs/decisions/`: architectural decision records (ADRs).
- `docs/THREAT-MODEL.md`: security requirements and release gate.

## Commands

- `swift test --package-path Packages/Core`
- `swift build --package-path Packages/Core`
- `swift format lint --strict --recursive App Packages/Core/Sources Packages/Core/Tests`
- `xcodegen generate`
- `xcodebuild -project Changelog.xcodeproj -scheme Changelog -sdk iphonesimulator CODE_SIGNING_ALLOWED=NO build`

Set the `IOS_RUNNER` repository variable to `macos-26` if `xcode-27` is
unavailable; changing the runner requires an explicit retry.

## Definition of done

Everything here is public; never include personal details.
Use synthetic data only. Keep Core independent of UI and backend frameworks.
Test relevant behavior, run applicable checks, and update product,
architecture and decision documents when affected. Do not claim unrun checks
passed. Do not publish personal information, secrets or private fixtures.

Accepted ADRs are binding. If a change conflicts with one, stop and file an
issue labeled `needs:decision`. If code and documentation disagree, code wins
for current behavior; flag the discrepancy and correct the documentation.
Record consequential decisions using the existing minimal ADR format.
