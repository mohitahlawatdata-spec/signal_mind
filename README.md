# SignalMind

A short daily brief of what changed in AI, with sources, matched to the project you are working on.

## Start it

You need [Docker](https://docs.docker.com/get-docker/). Then, from a fresh clone:

```sh
docker compose up
```

| What          | Where                                                    |
| ------------- | -------------------------------------------------------- |
| Web app       | <http://localhost:3000>                                  |
| API           | <http://localhost:8000/docs>                             |
| Health report | <http://localhost:8000/health>                           |
| Emails        | <http://localhost:8025>                                  |
| PostgreSQL    | `postgresql://signalmind:signalmind@localhost:5432/signalmind` |

To sign in, invite yourself, then ask for a link at the web app. The email arrives at the Emails address
above; nothing leaves your machine.

```sh
docker compose exec api python -m signalmind.invite you@example.com
```

The same command with `--remove` shuts someone out, and with no address it lists everyone.

The worker runs too. It adds the starter sources, but polls them only if `COLLECT_SOURCES=true` is in
`.env`. The first start takes a few minutes while images build.

- After pulling new code, use `docker compose up --build`.
- To reload as you edit, use `docker compose up --watch`.
- To change a port or another default, copy `.env.example` to `.env`.
- To start again with an empty database, run `docker compose down --volumes`. This deletes your local data.

## Work on it

You also need [uv](https://docs.astral.sh/uv/), Node.js 22.12 or later, and `make`.

```sh
make setup                       # install dependencies
docker compose up -d --wait db   # the tests use a real PostgreSQL
make check                       # everything that must pass before a merge
make format                      # fix formatting
make smoke                       # start the whole stack, test it, remove it
```

Tests create and drop their own databases, so they leave your local data alone. If PostgreSQL is not at
the address above, set `TEST_DATABASE_URL`.

To fill your local database with invented sources, events and briefs:

```sh
docker compose exec api python -m signalmind.sample_data
```

To see the sample brief in the web app, sign in once and finish the setup, then run the same command with your
address after it.

A job that fails is tried again, and after its last try it goes on the dead-job list:

```sh
docker compose exec worker python -m signalmind.jobs dead       # what failed, and why
docker compose exec worker python -m signalmind.jobs retry 42   # try job 42 again
```

To try the review page, put `REVIEWER_EMAIL=you@example.com` in `.env`, start again, load the sample
data and open <http://localhost:3000/review>. Two sample briefs wait there for tomorrow morning. The
emails arrive at the Emails address above. [docs/email.md](docs/email.md) says how it works.

To measure quality on 326 labelled items:

```sh
make quality                    # a free rehearsal: proves that it works, and gives no quality scores
make quality SPEND_UP_TO=25     # the real models, with ANTHROPIC_API_KEY in .env, for at most $25
```

The first real run takes an hour or more. We estimate that it costs about $15, and have not made one yet.
Answers are kept in `backend/.model_answers`, so after you change a prompt or a `RANK_` setting, the next
run pays only for the calls that this changes, and shows what it did to each score. Commit the results of
real runs, in `backend/quality_results`. The reviewer's Quality page has the claims to check by hand and the
weekly report from live use. The labels and their limits are
[described beside them](backend/src/signalmind/quality/labelled/README.md).

To rehearse restoring a backup, with the stack running: `./scripts/restore_drill.sh`.

To add a migration:

```sh
cd backend
uv run --env-file ../.env alembic revision --autogenerate -m "add sources"
uv run --env-file ../.env alembic upgrade head
```

## Find your way around

| Path                      | What is there                                                       |
| ------------------------- | ------------------------------------------------------------------- |
| `backend/src/signalmind/` | One Python package with a folder per module, plus `api` for HTTP    |
| `backend/migrations/`     | Database migrations                                                 |
| `web/`                    | The Next.js app, exported as plain files                            |
| `render.yaml`             | The staging site, deployed on every merge to `main`                 |
| `docs/`                   | [Decisions](docs/decisions.md), [sign-in](docs/sign-in.md), [email](docs/email.md), [staging setup](docs/staging.md), [alerts](docs/alerts.md), [restoring a backup](docs/restore.md), [personal data](docs/privacy.md), [the legal pages](docs/legal.md), [the security review](docs/security-review.md), [what is left before launch](docs/launch.md) and the [source rights table](docs/source-rights.md) |

[CLAUDE.md](CLAUDE.md) has the rules that every change follows.
