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
| 2026-12-28 | A model call's highest possible cost is recorded before it is sent, then replaced by the real cost | Calls at the same time cannot pass a cap together, and a crash leaves spending counted too high, not too low. |
| 2026-12-28 | The gateway repeats failed model calls itself, not the SDK | The SDK's own retries would hide calls, and their cost, from the caps. |
| 2026-12-28 | Spending caps of $10 a day, $75 a month and $2 a month for each workspace, as settings | The plan recommends $75. The other two are our guesses, to stop a runaway day and one heavy user. |
| 2026-12-28 | Only the ranking task may be given private data, and never on a model that keeps its inputs | Claude Opus 5.6 requires 30 days of retention. The gateway enforces this, so a changed setting cannot undo it. |
| 2026-12-28 | No automatic switch to another model when one refuses | The refusal has a name, so the caller decides. Batches cannot switch anyway. |
| 2026-12-28 | A site's name is looked up once, checked, and that address is used for the connection | Checking and then letting the HTTP client look again leaves a gap in which the answer can change. |
| 2026-12-28 | Items older than 30 days are not added | Many feeds list every post ever made, and each new item costs model time later. |
| 2026-12-28 | Live collecting is off unless `COLLECT_SOURCES` is true | Laptops and test runs should not poll other people's sites. |
| 2026-12-28 | An item joins a story only if the model says "same" about each item in it, and "unsure" counts as no | A repeated story costs a reader seconds. A wrong merge hides news and mixes up facts. |
| 2026-12-28 | Two GitHub releases, or two titles with different version numbers, are never merged, and no model is asked | Shared names make them look alike, and this case must never go wrong. |
| 2026-12-28 | Quotes are checked in the code and again by the database, and a claim's numbers must be in what it cites | The product rests on this, so it must not depend on a model or on one code path. |
| 2026-12-28 | An event is stored only once it has a checked claim, and its uncertainty notes are fixed sentences from the code | Every stored event can be shown, and nothing in it is a model's unsupported word. |
| 2026-12-28 | Only a feed can give independent evidence | Release notes, papers and model pages are written by the people whose work they describe. |
| 2026-12-28 | Finished jobs are deleted from the queue, and failed ones stay until someone retries them | `job_run` keeps the history, so the queue holds only what still needs work. |
| 2026-12-28 | The API checks the invite list on every request, not only at sign-up | Removing someone works at once, and a wrong setting at Supabase cannot let anyone in. |
| 2026-12-28 | Sign-in tokens are accepted only if they came from an emailed link or code | With a password, a person could claim an invited address that they cannot read. |
| 2026-12-28 | Links in our email carry a one-time token to a page with a button, next to a code to type | Links work on another device, and mail scanners that open links do not use them up. |
| 2026-12-28 | Docker Compose runs the real Supabase Auth server | Sign-in is tested as it will run, without an account. |
| 2026-12-28 | The time of the next brief is worked out from the profile when needed, never stored | A changed setting applies to the very next brief. |
| 2026-12-28 | One fixed list of topics for events and preferences | A preference always matches something. |
| 2026-12-28 | An email's key at Resend is the ID of its delivery row, written before sending | After a crash nobody can know whether an email went out. Offering it again under the same key is safe either way, for 24 hours. |
| 2026-12-28 | A brief is not sent more than 6 hours late | It is out of date by then, and every retry stays inside those 24 hours. |
| 2026-12-28 | Approval is stored on the brief, and sending checks it again | In review mode, a brief that something else marked as ready still cannot go out. |
| 2026-12-28 | The reviewer is one address in the settings | No page or database row can make someone else the reviewer. |
| 2026-12-28 | Links in briefs carry a random secret of that one email, after the `#` | They work without signing in, need no extra key to set up, and stay out of server logs. |
| 2026-12-28 | Rating and unsubscribing take a press on a page | Mail scanners open every link, and would otherwise rate and unsubscribe for people. |
| 2026-12-28 | An event is in a brief only if it is about a followed topic or matches a project, and reaches a lowest score | A short brief on a quiet day is right, and filler is not. A followed source raises the score but is not enough by itself. |
| 2026-12-28 | The weights and the lowest score are our first guesses, kept as settings and stored with each item | The labelled set can then show which ones to change, without guessing what an old brief used. |
| 2026-12-28 | Each event is judged against the projects in a call of its own | Nothing in one event can affect what is said about another, and one bad answer costs one event. |
| 2026-12-28 | Code lowers how sure a match is when the event does not name the component, and drops a release that the project already has | The model's judgement has no quotes behind it, so what can be checked is checked. |
| 2026-12-28 | If no model can answer in time, a brief is made without one, with matches by name that say so | A plainer brief is better than none, and a reached spending cap could otherwise stop briefs for weeks. |
| 2026-12-28 | At most two releases from one repository in a brief | A project that releases ten packages in a day must not push out everything else. |
| 2026-12-28 | Quality is measured on real items with open licences, in a database of its own, by the code that serves readers | Invented news would be too easy, and a second pipeline would drift from the real one. |
| 2026-12-28 | Without a model, `make quality` prints "not measured" in place of every quality score | A number that means nothing gets copied without its warning. |
| 2026-12-28 | Reports up to 10 days apart can be one event. It was 7 | With 7 days, 35 of the 105 repeats in the labelled set could never merge. Two databases of advisories copy each other late, so for other news the gain may be smaller. |
| 2026-12-28 | Still no pgvector | With every answer right, text search let all 105 labelled repeats merge, so finding similar items is not what holds merging back. A real run can still change this. |
| 2026-12-28 | A claim that a person is unsure about counts as not supported | A reader would doubt it too. |
| 2026-12-28 | People can open and search only events from their own approved, due briefs | A reviewer can still take back what has not been sent, and nobody learns what others were shown. |
| 2026-12-28 | Each decision about a project match is a row in `recommendation_change` | `updated_at` alone would lose what was decided before. |
| 2026-12-28 | Search reads the text of a person's own events, with no search index | A person has at most a few thousand. Add an index if it gets slow. |
| 2026-12-28 | YouTube is a separate list of links: no model reads it, and the database refuses a video in an event or claim | YouTube's rules limit combining its data with other data and across channels. |
| 2026-12-28 | Videos are deleted 30 days after we first stored them, even if they are still listed | Past briefs copy the title, so refreshing the item alone would not be enough. |
| 2026-12-28 | A YouTube channel that a user adds is switched on without a review | Every channel has the same terms, unlike blogs and repositories. |
| 2026-12-28 | A paper found through Hugging Face links to arXiv | The same paper from both has one address, so it is recognised as one. |
| 2026-12-28 | Render and Supabase, both in Singapore | Render has no region in India, and the API should be next to its database. |
| 2026-12-28 | The API and the worker both migrate before they deploy, one at a time | Either may deploy first, and neither should start on an old database. |
| 2026-12-28 | Render restarts the API on `/health/live`, and the uptime check watches `/health` | A stopped worker or database should raise an alert, not restart the API. |
| 2026-12-28 | Sentry for error alerts and the uptime check, without error messages | One free account does both. An error's message can quote private data. |
| 2026-12-28 | No named prepared statements | A pooler can hand over a connection on which those names are taken. |
| 2026-12-28 | An account is deleted at once by one database function, with its invite, queued jobs, private feed addresses and sign-in record | Several steps could stop half-way. Without the invite, a sign-in token that is still valid cannot make the account again. |
| 2026-12-28 | The export finds the private tables from their definitions | A table added later is included without anyone having to remember it. |
| 2026-12-28 | We store on which days someone opened something, and not what | "Do people come back" is one of the five targets. It needs no more than this. |
| 2026-12-28 | Each kind of problem raises at most one alert a day, for as long as it lasts | Sentry alone would email once and then stay silent. |
| 2026-12-28 | The API measures the queue's delay, not the worker | A stuck worker cannot report that it is stuck. |
| 2026-12-28 | YouTube channels are polled only while someone follows them, and user-added sources that nobody follows are deleted | They cost quota, and an address that someone typed can be private. |
| 2026-12-28 | The legal pages say that they are drafts until a lawyer has approved them | Nobody should mistake our words for checked ones. |
