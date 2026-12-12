Changelog = native iPhone app, dependency-free domain core.
Planned backend: shared storage, local journal + snapshot.
Public factory starts with CI-gated walking skeleton.

CodeQL's default setup remains active. A separate Swift shadow workflow
uses Xcode 26 and a manual app build with uploads disabled; verify extraction
of both `App/` and `Packages/Core` before changing the default setup.
On PRs, a read-only Linux gate uses the base branch's classifier to skip
macOS only when the complete diff has no build inputs. Unknown paths or
failed classification still run the shadow build. Main pushes and the
weekly schedule always run it. See [#32](https://github.com/kivarsha/changelog/issues/32).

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

App + Core exist as skeleton; storage, sync, extensions = future work. Cloud
boundary replaceable → another client stays possible.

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

Intended process, not claim whole loop works. First iteration: synthetic
inputs, strict CI checks, no enforced scope or privacy checks.

## Invariants

- Core imports no UI, storage or backend frameworks and has zero dependencies.
- UI reports a save only after a locally verified write.
- Shared state for widgets and shortcuts is a local App Group snapshot.
- Data stays private; examples and tests use synthetic data.
- Accepted ADRs bind changes unless superseded by a decision.

## How the factory works

Each idea gets one architecture/simplicity, design/accessibility,
security/privacy and test checklist review. Owner approves plans or decides
consequential options, not routine PRs. One-way doors need cross-family
council when verified tooling supports it.

Walking skeleton aims: plan, implement, test, merge, produce unsigned
simulator build. Native auto-merge uses the factory App and the strict CI
ruleset. The watchdog uses the same App to update one armed, behind PR per run.
Live synthetic routine idea and synthetic decision idea each got planner
comment; latter also got brief. Inference token excluded from gh-aw agent
container. Assignment stays disabled while its token is a canary → full
idea-to-merged-build loop and phone-push delivery not yet verified.
The same workflow also packages an unsigned iPhone IPA for local re-signing
and sideloading. CI holds no signing credentials and publishes no TestFlight
release. See [owner setup](OWNER-SETUP.md#try-changelog-on-an-iphone).
The merger closes blocked Copilot drafts unless halted. It uses the workflow
token to park and comment on the single linked open issue in this repository,
without expanding the factory App's permissions.
Merges made with the fallback workflow token may not trigger push workflows, so the six-hour
sweep builds latest unbuilt `main` revision. Intermediate merges can batch
into that artifact.

Both trusted-check jobs run the same `main` revision after PR CI. The evaluator
compares complete Git trees by object ID, reads changed blobs as text and runs
protected policy. Neither job checks out a PR, runs its scripts, or downloads
its artifacts. Unsupported inputs (including binary files, symlinks,
truncated responses, over 200 paths or over 2 MiB of changed blobs) fail
closed. The publishing job rechecks the live PR and posts results on its
head with a separate checks-only App. Its key stays in `factory`; the
merger and updater keep their write key in `factory-write`.
Control-plane diffs go to review only after the other three checks pass.
Neither model receives credentials or the
privacy denylist. Each round asks both model families for Blockers. A
missing or invalid verdict cannot pass. The App records each round before
inference; a second unsuccessful round sends the owner a decision brief.
After merge, the owner gets a guardrail summary on the PR and in the weekly
digest, including assignment-secret allowlist changes.

For `factory/plan-scope`, link exactly one open plan issue using GitHub’s
closing-issue link. On that issue, the owner posts one unedited comment:

```text
/approve-scope #17 123456
["App/Example.swift", "Packages/Core/Tests/CoreTests/Example*"]
```

Replace `17` with the PR number and `123456` with the numeric ID of the
unchanged Factory plan comment (from its permalink). Approve only the paths
needed for that plan, including both ends of a rename. Up to 25 paths;
wildcards may match only a filename suffix after a literal prefix. A plain
`/approve` resolves an assignment decision but grants no file scope.
Rerun the PR’s CI after approval. Each evaluation checks the seven-day
approval window and binds the result to the current base and head.

The owner must install the App and verify the source-pinned, strict ruleset
with a synthetic PR. Once the rules are active, the existing draft-ready and
merge gates check the issuer and the PR number, base and head in each result.
Copilot drafts still require a completed session, and `Blocked:` still stops
managed PRs from advancing. A green result from another PR with the same
commit is insufficient. Only a `CLEAN`
PR gets a head-matched native merge request; pending requests are withdrawn.
GitHub’s manual merge UI checks the commit, not this PR binding. A passing result is a
snapshot: expiry or a later issue edit does not revoke it. Keep ADR 0010’s
residual risk until enforcement is verified. Signing and TestFlight follow
public hardening.

Dependabot groups action and Swift patch/minor updates, waits seven days
cooldown, limits each ecosystem to three open update PRs. Generated gh-aw
lock files excluded; their pins change only via pinned gh-aw recompile.
Patch/minor Dependabot PRs become auto-merge eligible after triage and all
required checks. Other majors stay blocked until Copilot assigned and reports
release-note review; Firebase SDK majors need owner decision. Assignment stays
disabled until its environment PAT passes separate isolation check.

New decision briefs share one pinned **Decisions** issue
([ADR 0014](decisions/0014-decision-inbox.md)). Each source gets
a link to its inbox comment without a mention. The inbox batches notices for
30 minutes; urgent or blocking decisions can notify the owner immediately.
The rolling report links the inbox and waiting issues. Legacy source briefs
keep their answers. Phone-push delivery still needs owner confirmation.
The weekly digest links issues and pull requests marked `needs:decision`,
including parked briefs that still need an answer.

Only `kivarsha` answers: 👍 accepts the recommended letter, 🚀 selects A,
🎉 selects B, ❤️ selects C, 👎 holds, and 😕 asks a question. 👀 acknowledges
receipt only. The owner can also post `/decide A` or `/approve` on the source,
or `/decide #34 A` or `/approve #34` in the inbox. Fully qualified references
such as `kivarsha/changelog#34` also work. The controller polls every five
minutes; GitHub may delay it.
The latest inbox decision wins. Tied answers need clarification.
For legacy source briefs, remove conflicting command replies before retrying.
A sole `/reject` answers the question for status and parking but never authorizes assignment.

`needs:decision` and `decision:made` show status, not authorization. The
isolated assignment job rechecks the issue, edit state, source plan and live
owner answer before assigning. Neither a label nor unparking grants approval.
A hold, question, or ambiguous answer blocks assignment.
High risk and checked sensitive areas still require a decision pending #38.
GitHub has no atomic check-and-assign operation: a later hold cannot cancel
an already-started session.

An answer clears `factory:parked` only for a decision-specific deferral.
The bot's unedited parking notice must identify the active parking label
event and say `Resume when: the owner answers plan comment <plan-id>.`
The daily watchdog sends these parks to the decision controller so it checks
both source and inbox answers. The watchdog checks completed dependencies itself.
An isolation check, dependency, unknown condition or `factory:halt` remains
in force after the owner answers.

If plan verification fails, the workflow removes its own unverified plan
comment. An allowlisted author can add the label to
retry planning, but prior decision brief blocks replanning, so old reply
cannot authorize new plan. Then use new issue. Recovery still needs
end-to-end test.

The factory records six daily Actions metrics in one numeric ledger comment
per ISO week on the controls issue. Runs are grouped by UTC creation day.
It counts startup failures on `main`, red push CI on `main`, and distinct PR
heads with a failed required job. Job durations for observed PR SHAs and
the planner are split by Linux/macOS (minutes, not billing). macOS queue
wait measures the median minutes from job creation to start. Missing
observations stay unknown.

On Mondays a deterministic retro reads the previous week's ledger. Repeated
failures or queue delays can produce `factory:improve` issues with a baseline,
target and measurement window. At most three in seven days and three open;
unknown quota stops publication. The owner submits selected ideas through
the normal planner and assignment checks. Speed-only proposals need no
extra brief. A proposal to lower rigor requires an owner decision; the
current templates never propose weakening a check. No model, assignment
credential, PR checkout or run artifact is used. The digest contains owner
steps only; `factory:halt` on the controls issue pauses collection and filing.
Hidden numeric data on the digest records the queue collector's rechecks
per merge, p95 green-to-merge minutes and sample counts for the whole week.

One main-only assignment job handles planned issues and Dependabot majors.
It counts live Copilot PRs and reserves capacity from assignment until the
linked PR exists. Closed, parked and halted PRs do not occupy slots. The
reservation stays if the source issue closes or parks before the PR exists;
stop the task before removing its Copilot assignee. Dependabot triage records
the approved major-update head so a stale label cannot authorize a new head.
The queue uses creation time and holds the final slot for `factory:unblocker`
or an issue named by a `Blocked by #N` line in an occupied PR. It compares
backticked plan paths with live PR diffs (including renamed paths). A skip
does not reset queue age. A no-secret workflow relays close and park events
to the same queue sweep. If GitHub suppresses the event, such as for a PR
with a merge conflict, dispatch the assigner or let scheduled reconciliation
pick up the free slot.

Actions has planned $50 monthly cap; AI and other usage need separate limits.
Escalate unresolved decisions, failed security gates, suspected exposure,
billing uncertainty to owner. Never assume alert is spending stop.
