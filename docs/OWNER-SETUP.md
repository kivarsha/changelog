# Owner setup checklist

Do not post personal details, credentials or denylist contents in issues,
comments, logs or chat. Do not make the repository public until the separate
privacy gate is complete.

1. In GitHub account settings, open **Billing and licensing** and **Budgets
   and alerts**. Add a monthly Actions budget of $50 and verify that the
   budget stops usage at the limit. Check Copilot and other AI usage separately.
2. After reviewing the settings scripts and the exact revision, run
   `bash scripts/repo-settings/apply.sh prepare` with owner credentials.
   Review the output of `bash scripts/repo-settings/verify.sh`.
   Keep Copilot workflow-run approval enabled for now, and review each diff
   before re-running an agent-triggered workflow.
3. In repository **Settings > Copilot > Copilot in the cloud**, verify the
   firewall is enabled and no additional hosts are allowed beyond build needs.
   Ensure the agent has no private inputs or repository/environment secrets.
   Verify actual commit authors and trailers from a private test before
   relying on public agent commits; a profile display name can be personal.
   For red-CI repair, verify **Enable automations** is available and enabled,
   then verify Agent Merge can watch a same-repository PR. Agent Merge does
   not merge PRs; its fixes still require the factory's checks.
4. In repository **Settings > Environments**, verify the `factory`
   environment's deployment policy permits only the `main` branch and is
   effective on the current GitHub plan. Do not add secrets until the trusted
   jobs and their isolation have been reviewed.
5. After the public flip in step 8, the trusted merger is implemented, and
   the environment restriction is independently verified, review and run
   `python3 scripts/repo-settings/register_merge_app.py --headless` on a
   trusted computer with Python and the GitHub CLI signed in using owner
   credentials. Share its one-time form URL privately with the owner, who can
   paste it into the phone browser's address bar and follow GitHub's
   registration screen. Transfer the
   returned URL through a secure channel, never chat or logs, and paste it at
   the hidden terminal prompt. Install the App only on this repository. The
   helper sends the key directly to the `factory` environment without
   displaying it. The phone and GitHub registration flow is not yet verified.
6. If the chosen planner needs a personal Copilot token, create a fine-grained
   token with only the documented Copilot Requests permission. Store it only
   where the reviewed planner isolates it from agents and PR code. Do not
   create or enter it until that mechanism has been verified. GitHub documents
   a separate user token for programmatic Copilot issue assignment: repository
   metadata read and Actions, Contents, Issues and Pull Requests read/write.
   Scope that token to this repository and do not create it until the trusted
   assignment path has been reviewed.
7. Set the private-term denylist only in the reviewed trusted privacy
   environment or service. Never show, print, commit or send its value.
   The privacy guard and its secret input are not implemented yet.
8. After the owner authorizes a public flip, run
   `bash scripts/repo-settings/apply.sh public`.
   Verify secret scanning, push protection, Dependabot alerts, CodeQL and
   private vulnerability reporting. Verify collaborators-only interaction
   limits and renew them before expiration. Recheck protections after the flip.
9. After trusted check issuers exist and their behavior is verified, review
   and apply the `rules` phase with the verified App IDs, then inspect every
   required check, issuer and no-bypass rule. Do not enable automatic merging
   until all security gates and the loop test pass.
10. Only after PR jobs are proven secretless, return to **Settings > Copilot >
    Copilot in the cloud > Policies** and disable **Require approval for
    workflow runs**. This last step is manual and separate.

Signing credentials, App Store Connect and TestFlight setup belong to Phase 1B.
