# Alerts, and what to do

Alerts are emails from Sentry. Each kind of problem sends at most one a day, for as long as it lasts.
An alert names the problem and the lines of code, and never holds private data. The full details are in
Render's **Logs** for the same minute.

Commands run in Render: open **signalmind-worker**, then **Shell**.

| The alert says | Checked |
| -------------- | ------- |
| [`signalmind-api` is down](#the-uptime-check-failed) | Every minute, from outside |
| [`jobs failed for good`](#jobs-failed-for-good) | When a job fails its last try, and every hour |
| [`most of the day's model budget is spent`](#most-of-the-model-budget-is-spent), or the month's | Every hour |
| [`spending cap reached`](#spending-cap-reached) | At once |
| [`too many emails bounced`](#too-many-emails-bounced) | Every hour, over the last 7 days |
| [`an email was marked as spam`](#an-email-was-marked-as-spam) | Every hour, over the last 7 days |
| [`briefs missed their time` or `brief not sent`](#briefs-missed-their-time-or-brief-not-sent) | At once |

## The uptime check failed

Open the API's address with `/health` at the end.

- **It does not load:** open **signalmind-api** in Render and read **Logs** and **Events**. If it began with a
  deploy, click **Rollback**.
- **`"database":"unreachable"`:** open the project in Supabase. See whether it is paused, or whether
  [Supabase has a problem](https://status.supabase.com).
- **`"worker":"stopped"`:** restart **signalmind-worker** with **Manual Deploy > Restart service**. Jobs that were
  running start again by themselves.
- **`"queue":"late"`:** a job that could run has waited more than 15 minutes, so briefs may be late too. Restart
  the worker. If it stays late for half an hour, the worker has more work than it can do: look in its logs for
  the job that repeats, and set `COLLECT_SOURCES` to `false` until briefs are on time again.

## Jobs failed for good

A job is on this list after all its tries, so waiting does not help.

1. `python -m signalmind.jobs dead` lists each one with its reason.
2. One source keeps failing: open its address. If the site has moved or blocks us, switch it off in Supabase's
   SQL editor: `update signalmind.source set enabled = false where id = '<source_id>';`
3. Many different jobs failed at once: the cause was probably an outage. Check
   [Anthropic](https://status.claude.com), [Resend](https://resend-status.com) and Supabase.
4. "Unexpected" and the name of an error: this is a fault in our code. The lines are in Sentry.
5. Once the cause is gone: `python -m signalmind.jobs retry <number>`.

## Most of the model budget is spent

80% of the daily or monthly cap has gone. Nothing has stopped yet.

1. See what it went on, in Supabase's SQL editor:

   ```sql
   select task, count(*), sum(cost_usd) from signalmind.usage_record
   where created_at > date_trunc('month', now()) group by task order by 3 desc;
   ```

2. Many `event_writing` calls mean a lot of news, which is normal. The same story again and again is a
   fault: set `COLLECT_SOURCES` to `false` and tell a developer.
3. To allow more, raise `LLM_DAILY_CAP_USD` or `LLM_MONTHLY_CAP_USD` on the worker. Keep the limit in the Claude
   Console above it.

## Spending cap reached

Model calls have stopped until the day or month ends, in UTC. Briefs still go out, but plainer: projects are
matched by name only. Do as above. If the alert names a workspace, only that reader is affected.

## Too many emails bounced

At least 4% of the last week's emails came back, and [Resend may stop an account at 4%](https://resend.com/docs/knowledge-base/account-quotas-and-limits).
With few readers, one mistyped address is enough. We have already stopped sending to each address.

1. Open **Emails** in Resend, choose **Bounced** and read the reasons.
2. "Mailbox does not exist": correct the invite, or remove it.
3. Many addresses at the same company or at Gmail refuse us: check **Domains** in Resend. SPF, DKIM and DMARC must
   all be verified. Invite nobody new until this is solved.

## An email was marked as spam

Resend's limit is 0.08%, so at our size every complaint counts. We have already stopped sending to that person.
Do not write to them to ask why. If a second complaint comes in the same month, stop inviting people and look at
the subject lines and at how often emails go out.

## Briefs missed their time, or brief not sent

- **Missed:** the briefs were not built and approved in time. Open `/review`: did someone approve them? If they were
  never there, look at `python -m signalmind.jobs dead`.
- **Not sent:** Resend refused them or did not answer. Correct the cause, then
  `python -m signalmind.jobs retry <number>`, up to 6 hours after the brief's time.

## Try the alerts

After the first deploy, and after changing anything about alerts:

1. Suspend the worker for five minutes. The uptime check should email you.
2. Set `LLM_DAILY_CAP_USD` to `0.01` on the worker and wait until 30 minutes past the hour. With any spending
   that day, the budget alert should arrive. Set it back.
