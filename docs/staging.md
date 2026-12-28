# Set up the staging site

About 30 minutes, once. Afterwards every merge to `main` goes live by itself.

**Cost: $14 a month**, both parts at Render: $7 for the API and $7 for the worker. The web site,
Supabase and Sentry are on free plans. Prices checked on 28 December 2026.

Paste keys only into the pages named here. Never put them in a chat, an email or this repository.

## 1. Supabase: the database

1. Sign up at [supabase.com](https://supabase.com/dashboard) and click **New project**.
2. Name: `signalmind-staging`. Region: **Southeast Asia (Singapore)**. Plan: Free.
3. Click **Generate a password**, and save it in your password manager.
4. When the project is ready, click **Connect** at the top and choose **Session pooler**. Do not use
   "Direct connection" or "Transaction pooler": they do not work here.
5. Copy the address, and replace `[YOUR-PASSWORD]`, brackets included, with the password. This is your
   `DATABASE_URL`. It looks like `postgresql://postgres.abcd:password@aws-….pooler.supabase.com:5432/postgres`.
6. The sign-in address is `https://<project>.supabase.co/auth/v1`, where `<project>` is the part after
   `/project/` in the dashboard's own address. This is your `AUTH_URL`.
7. Open **Project Settings > API Keys** and copy the **publishable** key. Never use the secret one here.

## 2. Sentry: the alerts

1. Sign up at [sentry.io](https://sentry.io/signup/) and stay on the free **Developer** plan.
2. Create a project: platform **FastAPI**, name `signalmind`. Keep the option to be alerted about
   high-priority issues.
3. Copy the **DSN**, an address that starts with `https://` and contains `sentry.io`. Skip the rest of
   Sentry's instructions, because the code is already in place.

## 3. Render: the site

1. Sign up at [render.com](https://dashboard.render.com) with GitHub, on the free **Hobby** workspace,
   and let it see the `signal_mind` repository. Add a card under **Billing**: this is where the $14 is charged.
2. Click **New > Blueprint** and connect `signal_mind`. Branch: `main`.
3. Render finds three services and asks for these values:

   | Name                    | For            | Value                               |
   | ----------------------- | -------------- | ----------------------------------- |
   | `DATABASE_URL`          | API and worker | The database address from step 1    |
   | `SENTRY_DSN`            | API and worker | The address from step 2             |
   | `AUTH_URL`              | API            | The sign-in address from step 1     |
   | `NEXT_PUBLIC_AUTH_URL`  | Web            | The same sign-in address            |
   | `NEXT_PUBLIC_AUTH_KEY`  | Web            | The publishable key from step 1     |

4. Click **Deploy Blueprint** and wait until all three services say that they are live, about 10 minutes.
5. Open **signalmind-api**, click its address and add `/health` at the end. It should start with
   `"status":"ok"`. If not, see [If something is wrong](#if-something-is-wrong).
6. Now do the Supabase steps in [sign-in.md](sign-in.md). They need the database that this deploy has just
   filled. Then open **signalmind-web** and sign in.

## 4. The uptime check

1. Open **signalmind-api** in Render and copy its address.
2. In Sentry, open [New monitor](https://sentry.io/monitors/new/) and choose **Uptime**.
3. URL: the address with `/health` at the end. Interval: 1 minute. Timeout: 10 seconds. Leave the
   failure tolerance at 3.
4. Save it. Then go to **Monitors > Alerts > Create Alert** and choose **Alert on specific monitors >
   Connect Monitors**, and pick the one you just made.
5. When: **A new issue is created**. Then: **Notify on preferred channel**, with yourself as the member.
   Click **Create Alert**.

## 5. Prove that the alert works

1. In Render, open **signalmind-worker**, then **Settings**, and click the suspend
   button at the bottom.
2. An email from Sentry should arrive within about five minutes.
3. Resume the worker in the same place. Sentry closes the problem by itself.

## Adding a key later

Render asks for keys only the first time. When a pull request says that it needs a new one:

1. In Render, open the service it names, then **Environment**, then **Add variable**.
2. Enter the name and value, and choose **Save and deploy**.

| Name                    | Where to get it                                       | Where to put it | Without it |
| ----------------------- | ----------------------------------------------------- | --------------- | ---------- |
| `DATABASE_URL`          | Supabase: **Connect > Session pooler**                | API and worker  | Nothing starts |
| `SENTRY_DSN`            | Sentry: project **Settings > Client Keys (DSN)**      | API and worker  | No alerts |
| `ANTHROPIC_API_KEY`     | [Claude Console](https://platform.claude.com/settings/keys), with a monthly limit | Worker | News is collected but not written up |
| `GITHUB_TOKEN`          | GitHub: a fine-grained token with no permissions      | Worker          | 60 requests an hour, which is too few for all repositories |
| `YOUTUBE_API_KEY`       | Google Cloud: a key for the YouTube Data API v3 only  | Worker          | No videos |
| `RESEND_API_KEY`        | [email.md](email.md)                                  | Worker          | No briefs are built or sent |
| `RESEND_WEBHOOK_SECRET` | [email.md](email.md)                                  | API             | Bounces and complaints go unnoticed |

[legal.md](legal.md) says when to add `NEXT_PUBLIC_OPERATOR` and `NEXT_PUBLIC_CONTACT_EMAIL` to the web site.

Two settings are not secrets but also wait until email is set up: `EMAIL_FROM` on the worker, and
`REVIEWER_EMAIL` on the API and the worker. Add both before `RESEND_API_KEY`, or the worker does not start.

If a key leaks, make a new one where it came from, replace it here, and then delete the old one. For the
database, that is **Reset database password** in Supabase; the site is down until both services have it.

## If something is wrong

| What you see | What to do |
| ------------ | ---------- |
| The web site says that SignalMind did not answer, or signalmind-web fails to build with `Set NEXT_PUBLIC_API_URL` | Render did not fill in the two addresses. On **signalmind-web**, set `NEXT_PUBLIC_API_URL` to the API's address. On **signalmind-api**, set `WEB_ORIGIN` to the web site's address. No `/` at the end of either. Choose **Save, rebuild, and deploy** for both. |
| `/health` says `"database":"unreachable"` | Check `DATABASE_URL` on the API. Then open the project in Supabase: a free project pauses after a week without use, and has a button to restore it. |
| `/health` says `"worker":"stopped"` | Open **signalmind-worker** in Render and read **Logs**. **Manual Deploy > Restart service** starts it again. |
| `/health` says `"queue":"late"`, or another alert arrived | See [alerts.md](alerts.md). |
| A merge did not go live | Open the service's **Deploys**. A failed step stops the deploy and the previous version keeps running. Send us the lines around the error. |
| You need to undo a merge | Open the service's **Deploys** and click **Rollback** next to the last good one. The database is not rolled back. Render then stops deploying merges to that service until you turn automatic deploys on again in **Settings**. |

## How it works

- `render.yaml` describes the three services. Each one deploys when a commit that changes its folder
  reaches `main` and the checks pass, so a change to `docs/` alone deploys nothing.
- The API and the worker each bring the database up to date first. If that fails, neither new version
  starts. The web site deploys separately.
- `/health` reports the database, the worker, the queue and the running commit. The worker counts as stopped after
  60 seconds of silence. `/health/live` only says that the API answers, and Render uses it to decide on a restart.
- Alerts hold the type of an error and the lines of code, without the error's own message, which can quote
  private data. The full message is in Render's **Logs**.
