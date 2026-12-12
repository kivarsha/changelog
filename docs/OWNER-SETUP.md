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

The planner, credential isolation and automatic assignment are not yet
verified. Do not use real tokens before the staged checks above.
Fine-grained token requirements are documented for
[assignment](https://github.github.com/gh-aw/reference/copilot-cloud-agent/#authentication)
and [inference](https://github.github.com/gh-aw/reference/auth/#copilot_github_token).

Open the pinned **Decisions** issue and react on the comment for your idea.
👍 accepts the recommendation, 🚀 picks A, 🎉 picks B, ❤️ picks C, 👎 puts
the idea on hold, and 😕 pauses it for a question. 👀 means the factory saw
a command. It never approves work.

The source issue links to your brief. Expect one inbox mention for a
30-minute batch, or an earlier mention if a decision is urgent. The factory
checks reactions every five minutes, though GitHub may delay a run. Your
latest reaction counts. If two answers tie, remove the one you don’t want.

To answer by comment, use `/decide #34 A` or `/approve #34` in the inbox.
Substitute your source issue number. The full `kivarsha/changelog#34` reference also works.
On the source issue, use `/decide A`, `/decide B`, `/decide C` or `/approve`.
After you decide, the brief shows your choice and the date. If Copilot has
already started, putting the issue on hold won’t stop that session.
If you remove an answer and the question reopens, leave a fresh reaction
or command on the current brief. Check the source link for the full plan.

## Later hardening

1. Keep interaction limits at collaborators only and renew before expiration.
   Verify secret scanning, push protection, Dependabot alerts, CodeQL and
   private vulnerability reporting.
2. After the trusted check issuer and its environment restriction are
   independently verified, review and run
   `python3 scripts/repo-settings/register_merge_app.py --headless` on a
   trusted computer with owner credentials. Share its one-time form URL
   privately with the owner, who can paste it into the phone browser and
   complete registration. Transfer the returned URL securely, never in chat
   or logs, and paste it at the hidden terminal prompt. Install the App only
   on this repository. The helper sends the key directly to the `factory`
   environment. The phone and GitHub registration flow is not yet verified.
3. Set the private-term denylist only in a reviewed trusted privacy job or
   service. Never show, print, commit or send its value. The guard is not
   implemented yet.
4. After the walking loop works and the checks are implemented, review and
   apply the `rules` phase with the verified factory App ID. Verify strict
   mode, every check issuer and the no-bypass rule.

Signing credentials, App Store Connect and TestFlight setup follow hardening.
