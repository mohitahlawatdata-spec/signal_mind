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
| 2026-12-28 | A site's name is looked up once, checked, and that address is used for the connection | Checking and then letting the HTTP client look again leaves a gap in which the answer can change. |
| 2026-12-28 | Items older than 30 days are not added | Many feeds list every post ever made, and each new item costs model time later. |
| 2026-12-28 | Live collecting is off unless `COLLECT_SOURCES` is true | Laptops and test runs should not poll other people's sites. |
| 2026-12-28 | Finished jobs are deleted from the queue, and failed ones stay until someone retries them | `job_run` keeps the history, so the queue holds only what still needs work. |
| 2026-12-28 | The API checks the invite list on every request, not only at sign-up | Removing someone works at once, and a wrong setting at Supabase cannot let anyone in. |
| 2026-12-28 | Sign-in tokens are accepted only if they came from an emailed link or code | With a password, a person could claim an invited address that they cannot read. |
| 2026-12-28 | Links in our email carry a one-time token to a page with a button, next to a code to type | Links work on another device, and mail scanners that open links do not use them up. |
| 2026-12-28 | Docker Compose runs the real Supabase Auth server | Sign-in is tested as it will run, without an account. |
| 2026-12-28 | The time of the next brief is worked out from the profile when needed, never stored | A changed setting applies to the very next brief. |
| 2026-12-28 | One fixed list of topics for events and preferences | A preference always matches something. |
| 2026-12-28 | YouTube is a separate list of links: no model reads it, and the database refuses a video in an event or claim | YouTube's rules limit combining its data with other data and across channels. |
| 2026-12-28 | Videos are deleted 30 days after we first stored them, even if they are still listed | Past briefs copy the title, so refreshing the item alone would not be enough. |
| 2026-12-28 | A YouTube channel that a user adds is switched on without a review | Every channel has the same terms, unlike blogs and repositories. |
| 2026-12-28 | A paper found through Hugging Face links to arXiv | The same paper from both has one address, so it is recognised as one. |
