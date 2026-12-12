# Owner setup checklist

The repository is public. Use synthetic inputs only; never put personal data,
credentials or denylist contents in repository content, logs or chat.

## Walking skeleton

1. After reviewing this revision, the coordinator runs
   `bash scripts/repo-settings/apply.sh prepare` with owner credentials, then
   `bash scripts/repo-settings/verify.sh`. In **Settings > Environments**,
   verify that `factory` and `factory-assign` allow only `main`. Investigate
   any verification failures. No repository-level secrets are permitted.
2. Verify **Settings > Copilot > Copilot in the cloud** has the firewall on,
   with no extra hosts except those needed for builds. Verify agents have no
   access to environment secrets or private inputs. Workflow-run approval
   was disabled by the owner on 2026-12-11.
3. Before adding the assignment token, set `GH_AW_AGENT_TOKEN` in the
   `factory-assign` environment to a random synthetic value: `FACTORY_CANARY_`
   followed by exactly 64 lowercase hexadecimal characters. Never reuse it as a
   credential. Remove the assignment secret from `factory`. Run the
   **Synthetic factory isolation canary** workflow on `main`; it checks
   selected sandbox paths and attempts a connection to a local sink, without
   printing the values. Then dispatch it on a non-main ref and verify the
   environment policy denies the job. Inspect the run and its outputs for
   accidental exposure without repeating canary values.
4. The canary is a bounded surrogate, not a model run or proof that all
   reachable paths are clear. The planner uses `COPILOT_GITHUB_TOKEN` from
   `factory`. Keep the assignment token synthetic until the isolation review
   is complete.
5. To create the inference token, open
   [fine-grained personal access tokens](https://github.com/settings/personal-access-tokens)
   on the phone and select **Generate new token**. Select the owner's account
   and only `changelog`. Under **Account permissions**, set **Copilot Requests**
   to **Read-only**; grant no additional repository permissions. Choose an
   expiration, generate and copy it.
6. On the repository page, open **Settings > Environments > factory >
   Environment secrets** and replace `COPILOT_GITHUB_TOKEN` with the inference
   token. Do not use repository secrets. Never send the
   token in chat or paste it into an issue.
7. Set the Actions repository variable `FACTORY_PLANNER_ENABLED` to `true`;
   leave `FACTORY_ASSIGN_ENABLED` unset. Submit a synthetic idea and inspect
   the live planner run while the assignment token remains a canary. The
   default author allowlist is `kivarsha`. Confirm the owner receives a phone
   notification for a synthetic decision brief.
8. After the live isolation review, create the separate assignment token with
   **Only select repositories** and `changelog`. Set repository permissions
   **Actions**, **Contents**, **Issues** and **Pull requests** to **Read and
   write**; **Metadata** is automatically **Read-only**. Set a 30-day expiry.
   Replace `GH_AW_AGENT_TOKEN` in `factory-assign`. Record expirations privately
   and renew both tokens before they expire.
   Then set `FACTORY_ASSIGN_ENABLED` to `true` and add a comment to the
   synthetic idea as the owner to trigger assignment.
9. Verify **Enable automations** is available for Agent Merge and test that
   it can repair failed CI on a same-repository PR. Agent Merge does not
   merge PRs. Verify commit authors and trailers on a synthetic test before
   relying on public agent commits; a profile display name can be personal.
10. In **Billing and licensing > Budgets and alerts**, set a $50 monthly
   Actions budget and verify whether it stops usage at the limit. Monitor
   Copilot and other AI usage separately.

Issue #7 records successful assignment. Keep the isolation steps above for
rotation and recovery; do not request the assignment token again.
Fine-grained token requirements are documented for
[assignment](https://github.github.com/gh-aw/reference/copilot-cloud-agent/#authentication)
and [inference](https://github.github.com/gh-aw/reference/auth/#copilot_github_token).

## Later hardening

1. Keep interaction limits at collaborators only and renew before expiration.
   Verify secret scanning, push protection, Dependabot alerts, CodeQL and
   private vulnerability reporting.
2. Follow the [browser setup for the private check issuer](../scripts/repo-settings/check-setup.txt).
   The main-only setup workflow maintains one marked comment on issue #7.
   It checks every six hours in case an automated merge did not trigger a push run.
   Control-plane review uses the planner's existing `COPILOT_GITHUB_TOKEN`
   inference secret in the main-only `factory` environment.
   The check issuer needs Checks write and implicit Metadata read only.
   Do not use the merger registration helper for it.
   `bash scripts/repo-settings/verify.sh environments` checks the effective
   branch and tag settings for both environments without reading secrets.
3. After the trusted check issuer and its environment restriction are
   independently verified, review and run
   `python3 scripts/repo-settings/register_merge_app.py --headless` on a
   trusted computer with owner credentials. Share its one-time form URL
   privately with the owner, who can paste it into the phone browser and
   complete registration. Transfer the returned URL securely, never in chat
   or logs, and paste it at the hidden terminal prompt. Install the App only
   on this repository. The helper sends the key directly to the `factory`
   environment. The phone and GitHub registration flow is not yet verified.
4. Pause the merge workflow, let any running reconciliations finish, and
   cancel native auto-merge requests on open PRs before changing the rules.
   Instead of editing the ruleset in the browser, the owner can review
   `scripts/repo-settings/apply.sh` and run its `rules` phase with the
   independently verified numeric `FACTORY_APP_ID`. It keeps unrelated
   required contexts and their issuers. Run
   `bash scripts/repo-settings/verify.sh rules` with the same App ID after
   either setup path. Confirm GitHub blocks stale or wrong-source results
   before re-enabling the workflow. The settings scripts do not prove this behavior.
5. Once `main` requires any of `factory/invariants`, `factory/privacy`,
   `factory/plan-scope` or `factory/review`, the workflow expects all four
   from the same dedicated App. Test with two synthetic PRs that share a
   head: only the PR named in all four successful check runs should merge.
   Keep strict CI checks and the no-bypass rule in place. Leave merge queues
   off. The workflow requests native merge only for a `CLEAN` PR and cancels
   any request it finds still pending. GitHub checks the expected head at
   merge; the base, labels and check results can change after the workflow's
   last read. A manual merge or another merger does not verify this PR binding.
   If reconciliation or cancellation fails, inspect open PRs for pending
   auto-merge requests before resuming.

Signing credentials, App Store Connect and TestFlight setup follow hardening.
