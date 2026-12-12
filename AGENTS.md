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

## Branches

Use `<type>/<slug>` with short kebab-case slugs: `feat/` app features,
`fix/` bugs, `design/` UI/UX, `infra/` CI and factory, `docs/`, `chore/`.
GitHub manages `copilot/*` and `dependabot/*` prefixes.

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

## Factory controls

Only the owner may set or clear `factory:halt`, with one exception: the trusted
guard may set it on a verified privacy hit. Ping @kivarsha privately on that
path. Report only `privacy check failed`; never quote the match. Leave existing
halts for owner review.

Blocked Copilot work: keep the PR draft, prefix its title with `Blocked:`,
and state the blocker in its body. Keep one linked issue in this repository.
Do not commit placeholder changes. The controller closes the draft and
parks the linked open issue for manual review. This status notice has no
automatic resume condition.

To defer an open issue, the factory bot adds `factory:parked` to that issue
(create the repository label if missing).
For automatic resume, post one unedited bot comment after labeling:

```text
Parked: The implementation depends on the storage decision.
Resume when: issue #123 is completed.
<!-- factory-parked:v1:456 -->
```

Replace `456` with the ID of this issue's `factory:parked` **label event**.
Give the real reason and one condition. Use `issue #N is completed` for a
same-repository dependency or `the owner answers plan comment N` for this
issue's decision. `N` in the latter is the plan comment ID, not the issue number.
The daily watchdog verifies the condition. A valid owner answer can clear a
matching park immediately. Missing or ambiguous evidence leaves the issue
parked. Unparking grants no assignment authority.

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

