# Decision inbox

Status: Accepted

## Context
Individual briefs can flood owner. Factory-only changes may not affect
end-user data or app-user authentication.

## Decision
Keep the high-risk and checked-sensitive-area decision guards until
trusted-base checks are enforced. Sensitive form options cover real end-user
data or privacy, money, and app-user authentication.

Collect decisions in one pinned issue, one comment per decision. Batch
notifications for 30 minutes. Urgent or blocking decisions may notify
immediately. Support reactions and commands in the inbox; retain source-issue
commands. Link the inbox in the digest.

## Consequences
Each answer must remain bound to its source issue and be revalidated before
assignment. Batching must not bypass a required decision.

[#51](https://github.com/kivarsha/changelog/pull/51) merged the inbox,
reaction polling and source commands. Phone push unverified. Weekly retro
links `needs:decision` filters, not the pinned inbox. Inbox link pending.
