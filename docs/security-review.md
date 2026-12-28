# Security review

On 28 December 2026, of all parts of Release 1 together. Made by reading the code, running the tests and trying
the running stack on one machine. The hosted site did not exist yet, so its settings are not covered. This
is our own review, not an independent one.

**No serious finding is open.** What was found and could be corrected in the code is corrected.

| Area | What we checked | Result |
| ---- | --------------- | ------ |
| Access | Every route without a token, with a stranger's and with another person's. Every private table as another workspace, also with the rights of Supabase's login | Good. Tests fail if a new route or table is left out |
| Sign-in | Forged, expired and foreign tokens, tokens that do not prove an address, removed invites | Good. One gap closed: a request at the moment of deletion could have made an empty account again |
| Addresses from users | Private networks, redirects, names that change between check and use, sizes, slow answers, and feeds built to use up memory | Good |
| Links in emails | Guessing, reuse for another item, opening without a press, what reaches the logs, signatures on Resend's reports | Good |
| Dependencies | `pip-audit` and `npm audit` on the locked versions. Actions pinned by commit. The history of the repository for keys | No known weaknesses, no keys |
| Instructions hidden in sources | Where source text enters a prompt, what the model can do, what its answers can reach | Good by design: no tools, no private data beside untrusted instructions, quotes and numbers checked in code, links refused in model text. **Not tried against the real model**, because there is no key yet |
| Overload | Size of requests, database connections, polling | Three corrected: request size is limited, no request holds two connections, and sources are polled and kept only while followed |
| Browser | What a page may load, framing, addresses from sources | A content security policy added |

## Known and accepted for an invited pilot

- There is no limit on how often one address calls the API. Add one before opening sign-up to everyone.
- The sign-in session is in the browser's storage, as in every site that uses Supabase in this way. The content
  security policy and the lack of outside scripts lower the risk.
- The API's own documentation is public. So is this repository, for now.
- The reviewer sees everyone's briefs. Their mailbox therefore needs two-step sign-in.

## To check on the hosted site

1. The settings in [sign-in.md](sign-in.md), above all the hook, "Confirm email" and the other providers.
2. In Supabase, **Project Settings > Data API**: the `signalmind`, `jobs` and `auth` schemas are not exposed.
3. Two-step sign-in for GitHub, Render, Supabase, Resend, Sentry, Anthropic and the domain.
4. With the model key: give the pipeline a page that tells the model to do something else, and look at the event.
5. Read the API's and the worker's logs for a day, and look for addresses or texts.
