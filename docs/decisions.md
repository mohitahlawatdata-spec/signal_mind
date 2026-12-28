# Decisions

The main choices so far and why. Add a row when you make a choice that others must follow.

| Date       | Choice                                                                 | Why                                                                                          |
| ---------- | ---------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| 2026-12-28 | One Python package with a folder per module                            | One thing to deploy and test. Modules can become services if load ever needs it.             |
| 2026-12-28 | The web app is exported as plain files                                 | No second server to run.                                                                     |
| 2026-12-28 | Procrastinate, a job queue inside PostgreSQL                           | Scheduling and retries without another service.                                              |
| 2026-12-28 | No LangGraph in Release 1                                              | The daily run is a straight line of steps.                                                   |
| 2026-12-28 | No vector search in Release 1                                          | PostgreSQL text search comes first. pgvector is added if labelled tests show missed merges.  |
| 2026-12-28 | App tables in the `signalmind` schema, queue tables in `jobs`          | Supabase can expose `public` to browsers.                                                    |
| 2026-12-28 | Procrastinate pinned exactly, with its table definitions copied into a migration | Its tables must match its version, and old migrations must not change when it is upgraded. |
| 2026-12-28 | PostgreSQL 17 locally                                                  | Matches what Supabase runs.                                                                  |
| 2026-12-28 | Row-level security on every table, with the app switching to one of two restricted database roles | The login role skips row-level security, both locally and on Supabase, so policies alone would protect nothing. |
| 2026-12-28 | Shared content is written by a role that cannot read private tables | A mistake while processing public sources cannot expose a user's data. |
| 2026-12-28 | Preferences, briefs and ratings belong to a member of a workspace, not to the workspace | Team accounts later need no data move. |
| 2026-12-28 | Usage and job records outlive a deleted workspace, without its ID | Spending totals stay right. These records must therefore hold no private text. |
| 2026-12-28 | A source that a user adds is hidden from others until it has a policy | A feed address can itself be private. |
| 2026-12-28 | Render and Supabase, both in Singapore | Render has no region in India, and the API should be next to its database. |
| 2026-12-28 | The API and the worker both migrate before they deploy, one at a time | Either may deploy first, and neither should start on an old database. |
| 2026-12-28 | Render restarts the API on `/health/live`, and the uptime check watches `/health` | A stopped worker or database should raise an alert, not restart the API. |
| 2026-12-28 | Sentry for error alerts and the uptime check, without error messages | One free account does both. An error's message can quote private data. |
| 2026-12-28 | No named prepared statements | A pooler can hand over a connection on which those names are taken. |
