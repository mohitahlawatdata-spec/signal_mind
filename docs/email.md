# Email and review

## How a brief gets out

1. Every minute the worker looks for people whose next brief is less than `BRIEF_LEAD_HOURS` (12) away,
   and builds it.
2. In review mode (`REVIEW_BRIEFS`, on by default) the brief waits at `/review`. The reviewer gets one
   email about all new ones. They approve it, change or drop items first, or choose not to send it.
3. At the reader's chosen time an approved brief is sent. One that is not approved by then is never sent,
   and the reviewer gets an email about it. The worker also logs an error, which raises an alert.
4. Resend reports back. After a bounce or a spam complaint, that address gets no more email.

An approval can be taken back until the brief is sent. Turning review off does not release briefs that
already wait.

| Brief status | Meaning |
| ------------ | ------- |
| `draft`      | Being built |
| `in_review`  | Waits for the reviewer |
| `ready`      | Will be sent, or was sent: see its `delivery` row |
| `expired`    | Its time came before it was built and approved |
| `skipped`    | Not sent on purpose: nothing qualified, the reviewer said no, or emails are off |

A brief that could not be sent is on the dead-job list, and `python -m signalmind.jobs retry` tries it
again, up to 6 hours after its time.

## Set up Resend

Until these are set, the worker builds and sends nothing. Paste keys only into the hosting service.

1. **A domain** that you own. Use a part of it for this email only, like `mail.example.com`.
2. **Resend > Domains:** add it, and copy the records it shows to your domain's DNS settings. Leave click
   and open tracking off: tracking rewrites the links, which carry a secret.
3. **Resend > API Keys:** make one that can only send, for that domain. This is `RESEND_API_KEY`.
4. **Resend > Webhooks:** add `<the API's address>/email/reports`, with the events `email.sent`,
   `email.delivered`, `email.bounced`, `email.complained`, `email.failed` and `email.suppressed`. Its
   signing secret is `RESEND_WEBHOOK_SECRET`.

| Setting                 | Where          | Value |
| ----------------------- | -------------- | ----- |
| `RESEND_API_KEY`        | API and worker | Secret, from step 3 |
| `RESEND_WEBHOOK_SECRET` | API            | Secret, from step 4 |
| `EMAIL_FROM`            | API and worker | Like `SignalMind <brief@mail.example.com>` |
| `REVIEWER_EMAIL`        | API and worker | The reviewer's sign-in address. They must be invited too |
| `WEB_ORIGIN`            | API and worker | The web app's address |
| `API_URL`               | API and worker | The API's address |

Then send yourself a brief before you invite anyone. In Gmail, "Show original" should say PASS for SPF,
DKIM and DMARC, and the unsubscribe button next to the sender's name should work.
