# Before launch

**Not approved.** Only the owner can approve the launch, in the last row.

| Condition | Stands at |
| --------- | --------- |
| A restore drill succeeds | Works on one machine, with times in [restore.md](restore.md). **Not done on the hosted database** |
| A deleted account leaves no private rows | Proved by a test, also with the rights of Supabase's login. Deleting at Resend is by request only: [privacy.md](privacy.md) |
| The security review has no open serious finding | [True](security-review.md), for the code. The hosted settings are still to be checked |
| The five targets hold for two weeks of pilot use | **None is measured.** See below |
| A lawyer has approved the three pages | **No.** Questions are in [legal.md](legal.md) |
| The owner approves the launch | **No** |

## The five targets

The reviewer's **Quality** page shows where each stands, from real use. Today:

| Target | Needs | Result |
| ------ | ----- | ------ |
| 80% of rated items are relevant | 100 ratings in two weeks | Not measured |
| 70% of repeats are merged | A real run of `make quality`, with a model key | Not measured |
| 95% of claims are backed by their source | 100 claims checked by hand | Not measured |
| 50% of readers come back the next week | Two full weeks of use | Not measured |
| 95% of briefs arrive within 30 minutes | Two full weeks of use | Not measured |

## What is left, in this order

1. Accounts at Supabase, Render and Sentry: [staging.md](staging.md), then [sign-in.md](sign-in.md).
2. A key from Anthropic, a first real run of `make quality`, and the hidden-instructions check in
   [security-review.md](security-review.md).
3. A domain and Resend: [email.md](email.md). Try each alert once: [alerts.md](alerts.md).
4. Supabase's Pro plan, before the first reader's data is in it, then the drill in [restore.md](restore.md). A free
   project has no backups and pauses after a week without use.
5. The lawyer, and the gaps in [legal.md](legal.md).
6. Two weeks of pilot use, with the Quality page read every week.
7. The owner's decision.
