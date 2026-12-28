# Restore a backup

## What has been proved

`./scripts/restore_drill.sh` backs up the local database, restores it into a clean PostgreSQL 17, and compares every
row, the migrations and the access rules. Results on 28 December 2026, on a developer machine:

| Database | Backup | Restore | Result |
| -------- | ------ | ------- | ------ |
| The sample data with a sign-in, 12 MB | 0.4 s | 0.6 s | Every row the same, no problems |
| The same with 60,000 more items of about 5,000 characters | 10 s | 5 s | Every row the same, no problems |

**The hosted database has not been restored yet.** That needs the paid plan, and is a condition for launch.
These times say little about Supabase, which first has to create a project.

## The drill on Supabase

Needs the **Pro** plan ([what it includes](https://supabase.com/docs/guides/platform/backups): a backup every day, kept for
7 days). The restored copy is a second project and [costs extra](https://supabase.com/docs/guides/platform/clone-project)
while it exists. Supabase shows how much before you confirm. The live site is not touched.

1. Note the time. In Supabase, open **Database > Backups > Restore to new project**, and choose the newest backup.
2. When the new project is ready, copy its **Session pooler** address, as in [staging.md](staging.md).
3. On your machine, in `backend/`, put the address in `RESTORED` without letting your shell save it, and run:

   ```sh
   read -rs RESTORED && DATABASE_URL="$RESTORED" uv run python -m signalmind.restore_check
   ```

   It must end with "No problems found", and the row counts must look right for that day.
4. Note the time again, and write it below.
5. Delete the copy: it holds everybody's private data, and it costs money.

| Date | Backup from | Time taken | Result |
| ---- | ----------- | ---------- | ------ |
| Not done yet | | | |

## In an emergency

Choose one:

- **Restore over the live project** when all of it is damaged. The site is down meanwhile. First suspend
  **signalmind-worker** in Render. What people did since the backup is lost, up to a day.
- **Restore to a new project** when only some rows are missing. Copy those back by hand.

## After any restore

1. **Delete again who had left.** A backup brings back people who deleted their account after it was made. Search the
   API's logs in Render for `account deleted`, and for each `user_id` since the backup run
   `python -m signalmind.privacy delete-id <user_id>`. Do this before you resume the worker, or they get a brief.
   Render keeps logs for a limited time, so do it the same day.
2. Run `python -m signalmind.restore_check`.
3. Supabase does not keep the passwords of extra database logins. We have none, but if one was added, set it again.
4. In a new project the address, the keys and the sign-in settings are new. Follow [sign-in.md](sign-in.md) and change
   `DATABASE_URL`, `AUTH_URL`, `NEXT_PUBLIC_AUTH_URL` and `NEXT_PUBLIC_AUTH_KEY` in Render.
5. Resume the worker. Emails that went out after the backup may be tried again. Resend ignores a repeat within
   24 hours, and we never send a brief more than 6 hours late.
