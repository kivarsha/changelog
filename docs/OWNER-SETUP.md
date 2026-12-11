# Owner setup checklist

The repository is public. Use synthetic inputs only; never put personal data,
credentials or denylist contents in repository content, logs or chat.

## Walking skeleton

1. After reviewing this revision, the coordinator runs
   `bash scripts/repo-settings/apply.sh prepare` with owner credentials, then
   `bash scripts/repo-settings/verify.sh`. In **Settings > Environments >
   factory**, verify that deployment branches allow only `main`. Investigate
   any verification failures. No repository-level secrets are permitted.
2. Verify **Settings > Copilot > Copilot in the cloud** has the firewall on,
   with no extra hosts except those needed for builds. Verify agents have no
   access to environment secrets or private inputs. Workflow-run approval
   was disabled by the owner on 2026-12-11.
3. Only after the planner and credential isolation have been reviewed, open
   [fine-grained personal access tokens](https://github.com/settings/personal-access-tokens)
   on the phone and select **Generate new token**. For the assignment token,
   select the owner's account as resource owner, **Only select repositories**
   and `changelog`. Set repository permissions **Actions**, **Contents**,
   **Issues** and **Pull requests** to **Read and write**; **Metadata** is
   automatically **Read-only**. Choose an expiration, generate and copy it.
4. On the repository page, open **Settings > Environments > factory >
   Environment secrets > Add secret**. Name it `GH_AW_AGENT_TOKEN`, paste the
   assignment token and save. Do not use repository secrets. Never send the
   token in chat or paste it into an issue.
5. Create a separate fine-grained token for inference, selecting the owner's
   account and only `changelog`. Under **Account permissions**, set **Copilot
   Requests** to **Read-only**; grant no additional repository permissions.
   Generate and copy it, then add it to the same `factory` environment as
   `COPILOT_GITHUB_TOKEN`. Record the expiration privately and renew both
   tokens before they expire.
6. Verify **Enable automations** is available for Agent Merge and test that
   it can repair failed CI on a same-repository PR. Agent Merge does not
   merge PRs. Verify commit authors and trailers on a synthetic test before
   relying on public agent commits; a profile display name can be personal.
7. In **Billing and licensing > Budgets and alerts**, set a $50 monthly
   Actions budget and verify whether it stops usage at the limit. Monitor
   Copilot and other AI usage separately.

The planner, credential isolation and automatic assignment are not yet
verified. Do not create the tokens until step 3's review is complete.
Fine-grained token requirements are documented for
[assignment](https://github.github.com/gh-aw/reference/copilot-cloud-agent/#authentication)
and [inference](https://github.github.com/gh-aw/reference/auth/#copilot_github_token).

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
