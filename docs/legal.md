# The privacy, terms and sources pages

`/privacy`, `/terms` and `/our-sources` are **drafts for a lawyer. They are not legal advice**, and each page says so.
They describe what the code does today. The texts are in `web/app/(legal)/`.

## To fill in

1. `NEXT_PUBLIC_OPERATOR`: the legal name of whoever runs SignalMind.
2. `NEXT_PUBLIC_CONTACT_EMAIL`: an address that somebody reads.
3. Every other gap in [brackets] on the pages.

Set the two values on **signalmind-web** in Render. After the lawyer approves, remove the "Draft" notice in
`web/app/(legal)/layout.tsx` in the same change that puts in the date.

## Questions for the lawyer

1. **Who is responsible,** and in which country? Readers may be in India, the European Union and elsewhere.
2. **India's data protection act:** its main duties are due to apply from May 2027. What must be in place by then:
   the notice, consent, a complaints contact, how children are kept out?
3. **Consent.** The sign-in page says that signing in accepts the terms and the privacy page. Is that enough, or is a
   box to tick needed?
4. **The reviewer** reads people's briefs before they are sent, with their address and what we say about their
   projects. Is the notice on the privacy page enough?
5. **Sending project descriptions to Anthropic** in the United States: which agreement and which notice does this need? The
   same for Resend, Supabase, Render and Sentry. Each offers a data processing agreement. Which must be signed?
6. **Release notes on GitHub:** we assume that a project's open source licence, or the right to quote, covers short quotes
   from its release notes. Is that right? Also for facts from Hugging Face, whose terms do not mention its API.
   See [source-rights.md](source-rights.md).
7. **YouTube** requires that our terms bind users to YouTube's terms, and that our privacy page links to Google's and
   names a contact. All three are there. Is the wording enough?
8. **Emails have no postal address.** Some countries require one in commercial email. Does this one count, and
   which address should we use?
9. **Liability, warranties, governing law** and how disputes are settled: the terms leave these open.
10. **How long after a request must we answer,** and to which authority can people complain?
