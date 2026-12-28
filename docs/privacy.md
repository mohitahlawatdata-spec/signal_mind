# Personal data: export and deletion

People do both themselves under **Settings > Your data**. For someone who writes to us, first make sure that
the message comes from the address of the account. Then, in the worker's **Shell** at Render:

```sh
python -m signalmind.privacy export someone@example.com > their-data.json
python -m signalmind.privacy delete someone@example.com
```

## What deletion removes

| Where | What happens |
| ----- | ------------ |
| Our database | Everything in their workspace, their invite, their waiting jobs, and feeds that only they had added, at once |
| Supabase's sign-in | Their user, sessions and log lines, at once, in the same step |
| Supabase's backups | Gone after 7 days on the Pro plan. After a restore, [delete them again](restore.md#after-any-restore) |
| Resend | Sent emails stay for up to 30 days, and in its backups for 7 more. See below |
| Anthropic | What the model was told is deleted within 30 days, or later if it was flagged |
| Render's logs | Random IDs only, until the logs expire |

What stays: what each model call cost, without saying for whom, and one log line with the random user ID.

An email that is being sent at that very moment still arrives. The reviewer cannot be deleted until
`REVIEWER_EMAIL` names someone else, because every brief waits for them.

## Emails at Resend

Resend has no button or API call that deletes one sent email. It removes them after 30 days by itself. If someone
has a legal right to have them removed earlier, [ask Resend's support](https://resend.com/security/gdpr) with the IDs
of the emails. The delete command prints them, and the log line `account deleted` has them.

Also check **Audiences** and **Suppressions** in Resend. We add nobody to an audience. A bounced address
stays on the suppression list until you remove it there.

## After the first real deletion

Look once in Supabase's SQL editor that nothing is left. Both should give 0:

```sql
select count(*) from auth.users where email = 'someone@example.com';
select count(*) from auth.audit_log_entries where payload::text like '%someone@example.com%';
```
