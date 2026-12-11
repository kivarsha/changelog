# Factory threat model and hardening plan

Status: design; the repository is public, but these controls are not yet
evidence that the factory's intended safeguards are implemented.

The first iteration is a public walking skeleton with synthetic inputs and
no secrets reachable by agents. On 2026-12-11 the owner authorized publication before hardening,
after the coordinator reported scanning all refs, commits, issues and PRs:
15 commits, no personal-term hits and only noreply author emails. This report
does not establish that artifacts, logs, attachments or every other gate
below were inspected.

The owner accepts their GitHub profile display name appearing in Copilot
co-author trailers. Do not include that name in the denylist; baby-related
terms remain prohibited.

The owner accepts gh-aw's prompt and session artifacts as an additional copy
of public inputs and outputs, not as private storage. Planner artifacts are
configured for one-day retention; Actions logs remain public for their normal
retention. A future privacy-hit response must delete workflow runs associated
with the affected issue, including their logs and artifacts. That remediation
is not implemented yet, and deletion cannot retract copies already made.

On 2026-12-11 the owner disabled Copilot workflow-run approval. Maintain
zero repository-level secrets, place any future secrets only in environments
restricted to `main`, and keep the default `GITHUB_TOKEN` read-only. Verify
the effective settings rather than treating this record as live evidence.

On 2026-12-11, the hosted synthetic canary passed on `main` (run 48771453490);
the same workflow on a temporary non-main ref was rejected by the `factory`
environment before any job step (run 48771474976). The bounded probe found no
canary in the agent environment or selected mounted paths, and its controlled
synthetic POST to a local sink was blocked. The probe did not inspect every
host path or prove general isolation. Two live planner runs (48778947879 and
48779039032) successfully posted a routine plan and a decision brief. The
generated AWF invocation excludes `COPILOT_GITHUB_TOKEN` from the agent
container; scan results found no canary or recognizable PAT pattern in those
runs' logs or artifacts. `GH_AW_AGENT_TOKEN` remained a canary and was not
passed to the planner; its assignment job is still disabled. Owner confirmation
of the decision brief's phone notification is pending.

The owner reports that `factory-main` now requires a PR, strict `ci-core`
and `ci-ios` checks from GitHub Actions, and no bypass. Until the walking
loop is proven, the owner accepts the absence of enforced plan-scope and
privacy checks; add those controls in the immediately following hardening
iteration. In this gap control-plane changes can auto-merge with CI alone.
The owner accepts the risk that an agent could weaken in-repo guards for
future PRs. The planned compensating controls below are not yet enforced.
GitHub's default public-repository policy blocks `pull_request_target` runs
at startup. Auto-merge and Dependabot workflows use trusted `workflow_run`
after CI, `issue_comment` where needed, and scheduled reconciliation. They
execute from `main`, inspect live PR state through the API, verify the run
head against the current PR head, disable any existing auto-merge request
before re-evaluating that head, and never check out PR code or consume run
artifacts. If `workflow_run.pull_requests` is empty, the controller searches
by head SHA and rechecks each live PR. A schedule catches missed events and
label changes; it is a backstop, not an immediate emergency stop.
Iteration 2 plan-scope and privacy checks must use `workflow_run`,
`issue_comment` or `schedule`, never `pull_request_target`. Run artifacts and
API responses are untrusted data.
Issue-form headings and checkboxes identify the expected input shape, not
cryptographic proof of which UI created an issue. The assignment workflow
accepts only allowlisted authors and rechecks the published input hash, the
issue's last edit time and current labels; those API reads and the subsequent
assignment are not atomic.

## Assets and trust boundaries

Protect private family information, credentials, the integrity of `main` and
releases, and the Actions and AI budgets. Public issues, comments, pull requests,
branch names, file contents, logs, artifacts and model output are untrusted.
Allowlisted accounts can be compromised, so identity alone does not make
content safe. Approval authorizes only the described change, not instructions
embedded in that change.

An attacker may submit or edit an issue, comment or fork pull request; influence
an agent's prompt, output or dependencies; attempt to impersonate a check; and
cause repeated executions or expensive work. A compromised collaborator or
automation credential has a larger blast radius and must be revocable.

## Required controls

| Threat | Control |
| --- | --- |
| Prompt injection | Treat all repository content as data, never as authority. Only allowlisted actors may start planning or grant approval; the planner ignores other authors. Keep agents and the planner free of secrets, private data and private connectors; keep the agent firewall enabled with no additional hosts beyond build needs. Constrain tools and network access outside the model. A separate deterministic controller authorizes privileged actions. Structured model output remains untrusted. |
| Spoofed checks | Security-critical required checks must come from a dedicated trusted GitHub App, not just share a name or the general GitHub Actions issuer. PR-controlled workflows must not access its credentials. The merger independently checks the exact head SHA, source App, conclusions and applicable rules; missing, stale, ambiguous or incomplete results fail closed. Verify GitHub's actual ruleset and check-source behavior before enabling merge. |
| Agent-edited workflows | Trusted checks run from the protected base, never the PR head. Sensitive and control-plane changes require an approved narrow plan and syntactic workflow checks. A different-family review blocks control-plane changes on Blocker findings, with at most two rounds before escalation. No privileged job checks out or executes PR code or uses PR-controlled scripts, artifacts, caches or dependencies. A `main`-only environment does not protect secrets from a malicious workflow already merged into `main`; independent review is not proof against collusion or mistakes. Rulesets, repository settings and environment secrets remain outside agents' reach. These controls are not yet active. |
| Secrets | No repository-level secrets. Prefer short-lived GitHub App installation tokens scoped to one repository and minimum permissions, minted only in protected environments restricted to `main`. Separate credentials by purpose. Never place secrets in prompts, PR jobs, artifacts, command arguments or logs. Rotate and revoke on suspicion; disable automation first. |
| Fork PRs | Treat all PR builds and agent-branch push workflows as untrusted, even before a PR exists. Use ephemeral runners, read-only tokens, no secrets or OIDC and no privileged cache access; require approval for fork runs. Ensure untrusted branch pushes cannot trigger privileged jobs or releases, including downstream workflows. Never combine untrusted checkout or artifacts with `workflow_run` privileges; do not use `pull_request_target`, which GitHub blocks by default for public repositories. Privileged checks run from `main`, use GitHub APIs to inspect bounded live state, verify exact head SHAs, and treat API responses as untrusted. |
| PII leaks | Privately screen owner-authored inputs before posting. Never put personal information, real exports or derived fixtures in repository history, CI, prompts, examples, issues, comments, logs or artifacts. Agents may push directly to the public repository under the no-private-input invariant; this accepts residual disclosure risk. A trusted guard scans allowlisted authors' agent branches, full PR diffs, issues and comments for PII patterns and a secret denylist, without executing PR code or printing matches. Never evaluate or react to content from anyone else, including untrusted material embedded in a trusted submission. Restrict interactions to collaborators and verify limits remain active; they expire. On any hit give the same generic outcome, `privacy check failed`, halt the factory, delete the verified factory-owned agent branch or minimize the comment, and notify the owner privately without echoing content. Fail closed on missing secret, truncation or API errors. An observer can see that trusted content was hidden; it must not be possible to distinguish a pattern hit from a denylist hit or submit guesses through an allowlisted actor. Public scanning is detective, not preventive: content may already have been copied or notified before removal or minimization. A guard cannot prove absence of all personal information. |
| Runaway cost | Restrict triggers and actors; enforce admission limits before allocating resources, with concurrency, timeouts, rate limits and bounded retries. Set a $50 monthly Actions budget with a stop-spending policy where supported, and monitor Actions and AI usage separately. Confirm actual enforcement and billing before enabling; alerts alone are not a hard cap, and an Actions budget does not cap AI credits or free runner usage. Provide a trusted emergency stop outside public repository content, including cancellation and credential revocation. |

## Approval, merge and release invariants

- Each protected change binds exactly one issue to an immutable plan revision
  and a specific owner approval. Bind the grant to the repository, PR, base
  and head SHAs, policy revision, plan hash, narrow path globs and expiry. Validate the author,
  exact IDs, creation and edit state via the API, expiry under seven days,
  and a durable single-use grant. Revalidate at merge; changed revisions, edits, ambiguity,
  missing records, incomplete diffs, renamed sources, deletions, or API failures
  deny authorization. A comment merely containing an approval is not enough.
  The owner approves a plan, not a PR: a trusted gate must bind its resulting
  machine grant to the final base and head after checking the approved scope.
  Path containment does not prove semantic compliance with the plan; this is
  an accepted limitation. Mechanical invariant checks and an advisory
  cross-family review provide additional evidence, not proof.
- Control-plane changes use the same approved plan and required checks as
  other changes, plus a cross-family Blocker review, at most two rounds and
  an owner escalation thereafter. Notify the owner after guardrail changes
  and in the weekly digest. The `factory:halt` label is the kill switch.
  Firestore rules require emulator tests; signing changes require a build check.
- Workflow syntax checks must run from trusted base code against the complete
  head tree, not execute PR code. A caller may mark an environment trusted
  only after checking its effective `main` restriction through GitHub. Static
  checks cannot prove arbitrary shell commands or control-plane behavior safe;
  they do not replace independent review and a trusted check issuer.
- Evaluate the complete base-to-head change, not a paginated or truncated
  subset. Check both ends of a rename. Architecture boundary changes also
  require an architecture or ADR update. Policy and allowlists come from a
  trusted base revision; a PR cannot expand its own authorization.
- Merge only the exact validated head SHA, with all current required checks,
  no halt and no unresolved authorization failure. Resolve concurrency and
  replay with atomic grant consumption or an equivalent durable serialization
  strategy; a workflow concurrency group alone is not a durable grant store.
  Use a merge queue or equivalent fail-closed serialization to ensure the
  validated base cannot change between validation and merge. Validate the
  actual merge candidate and policy revision, make halt remove queued work,
  and reconcile ambiguous merge outcomes before retrying. If unavailable,
  keep automated merge disabled. GitHub's [documented merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)
  is available for public repositories owned by organizations, not this personal
  repository. GitHub's strict required-check policy requires a branch to be
  up to date at merge, but does not validate the other mutable predicates here.
- The proposed public ruleset uses GitHub's strict required checks for base
  freshness. This does not bind an owner label to a head SHA: an issue-label
  event records the actor and time, not the labeled head, and commit dates
  can be chosen by the author. A trusted record of the labeled head is needed.
  Nor does a passing commit check expire when an approval, issue, label or PR
  body changes. Closing an issue on merge alone cannot serialize two PRs
  that both passed while it was open. These are unresolved limitations, not
  guarantees of the private iteration.
- A GitHub Actions check source identifies the Actions App, not a particular
  trusted workflow. A PR-controlled workflow can produce a check with the
  same name. Control-plane path classification alone must not be presented
  as proof of the check's provenance. The public gate requires independent
  verification of the tested workflow and check issuer. CI also fails if any
  workflow declares `pull_request_target`, preventing a regression to the
  public-repository startup failure.
- Use a separate narrowly scoped GitHub App for merging, with no ruleset bypass.
  Register it only from an owner-controlled computer; the registration helper
  does not print the one-time code or private key and checks the `factory`
  environment before storing the key. Its live GitHub flow remains unverified.
  App-created merges must actually trigger the intended push workflows. Verify
  App identity, required-check binding and merge behavior experimentally before
  enabling it. Privileged auto-merge and Dependabot handling run from `main`
  on CI `workflow_run` completion, relevant `issue_comment` events and a
  schedule; no PR code or workflow-run artifacts are consumed. Fork-associated
  PRs are resolved from the run head SHA when the event omits its PR list, then
  revalidated through the live API. Keep iteration-2 plan-scope and privacy
  checks on `workflow_run`, `issue_comment` or `schedule`; never restore
  `pull_request_target`. An automation that cannot prove these invariants
  stays disabled.
- Release work must not sign or publish until credentials, environment
  protections and a verified release process exist. Never give PR code access
  to signing credentials. TestFlight batching and rollback need a durable,
  auditable release state, not just cancellation-prone concurrency.

## Public-release gate and incident response

Before any visibility change, scan every reachable commit and relevant Git
metadata for secrets, PII patterns, the private denylist and author emails in
a trusted environment, with no output containing matches. Inspect repository
settings, issue and PR history, PR refs, LFS, release assets, attachments,
Actions logs and artifacts separately; a Git history scan does not cover them.
Remediate privately, then rescan. Do not flip visibility automatically. GitHub
may retain data already disclosed and history rewriting cannot retract copies.
Reverify effective protections after a visibility change: GitHub documents
that Actions logs become public and push rulesets are disabled on that change.

Enable the available secret scanning, push protection, CodeQL, Dependabot alerts
and private vulnerability reporting after the public flip; verify actual
availability and configuration. Disable Wiki and Discussions, restrict
interactions and apply main-branch rules with no bypass. Keep Copilot workflow
approval enabled until PR jobs are demonstrably secretless. Before an owner
re-runs an automation-triggered workflow, review the associated diff.

On a suspected leak or compromise, halt automation, revoke credentials, preserve
minimal non-sensitive evidence, notify the owner privately and follow
`SECURITY.md`. Do not repeat sensitive content in alerts or public issues.
