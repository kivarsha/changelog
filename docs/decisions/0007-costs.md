# Budget and billing

Status: Accepted

## Context
The factory should avoid unexpected usage costs.

## Decision
Use the owner's Copilot Business seat and GitHub Free for the public repo.
Set a $50 monthly Actions safety cap and verify actual enforcement.

## Consequences
Public standard runners are free under the stated plan; AI and other usage
may bill separately and need independent monitoring and limits.
Actions minutes are charged to the repository owner. Agent Merge AI credits
are charged to the user who enables it for a PR. Verify actual usage and
account policies before relying on either service.

Sources: [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
and [Agent Merge usage](https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/watch-and-fix-pull-requests).
