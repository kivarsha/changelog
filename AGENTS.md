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

Set `IOS_RUNNER` repository variable to `macos-26` if `xcode-27`
unavailable; runner change requires explicit retry.

## Definition of done

Everything here public; never include personal details.
Synthetic data only. Keep Core independent of UI and backend frameworks.
Test relevant behavior, run applicable checks, update product, architecture,
decision docs when affected. Never claim unrun checks passed. Never publish
personal information, secrets or private fixtures.

Accepted ADRs binding. Change conflicts with one → stop, file issue labeled
`needs:decision`. Code and docs disagree → code wins for current behavior;
flag discrepancy, correct docs. Record consequential decisions in existing
minimal ADR format.

## Routing

Show, don't tell. Lead with evidence or the question. No recap.

Style:
- Non-owner text (plan comments, PR bodies, commits, code comments, docs,
  agent messages): `caveman` full. Commits: `caveman-commit`.
- Owner-facing text (briefs, @mentions, digest, owner-action issues,
  guardrail summaries, TestFlight notes, app UI copy): `humanizer`.
- Never compress: code, commands, paths, numbers, errors, security/legal
  wording. Never humanize factory markers, JSON, `/decide` commands.

| Task | Skill |
|---|---|
| PR body | `pr` |
| Edit AGENTS.md, skills, agents | `writing-for-agents` |
| SwiftUI UI critique | `review-ios-ui-apple-hig` |
| VoiceOver, Dynamic Type, Voice Control | `ios-accessibility` |
| Red PR check | `diagnose-ci-gate` |
| Commit message | `caveman-commit` |
| Owner-facing prose | `humanizer` |

