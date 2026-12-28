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
