# Sign-in

People sign in with a link or code sent by email. There are no passwords. Supabase Auth sends the email
and issues the token; the API checks the token and the invite list on every request.

## Who may sign in

Only addresses in the `signalmind.invite` table. Manage it with `python -m signalmind.invite`, or in
Supabase's SQL editor, with the address in lower case:

```sql
insert into signalmind.invite (email) values ('someone@example.com');
```

## Set up a Supabase project

Run the migrations first, because the hook below is a database function. Names in the dashboard may
change.

1. **Authentication > Hooks > Before User Created:** choose the Postgres function
   `signalmind.refuse_uninvited`. Without it an uninvited person gets an email and an empty Supabase user,
   though the API still refuses them.
2. **Authentication > Providers > Email:** on, with "Confirm email" on. Turn off every other provider.
3. **Authentication > URL configuration:** the site URL is the web app's address with no `/` at the end.
   Add `<that address>/sign-in/confirm/` to the redirect URLs.
4. **JWT signing keys:** use an asymmetric key (ES256 or RS256). The API accepts no token signed with the
   old shared secret.
5. **Settings:** `AUTH_URL` for the API is `https://<project>.supabase.co/auth/v1`. The web build needs
   the same value as `NEXT_PUBLIC_AUTH_URL`, and the publishable key as `NEXT_PUBLIC_AUTH_KEY`. None of
   these is a secret.
6. **Authentication > SMTP:** Resend, once there is a domain. Then paste
   [`web/public/email/sign-in.html`](../web/public/email/sign-in.html) into both the "Confirm sign up" and
   the "Magic link" templates.

Until step 6, Supabase's own sender allows [two emails an hour](https://supabase.com/docs/guides/auth/rate-limits),
and new free projects [cannot change its templates](https://supabase.com/changelog/46599-changes-to-email-template-customisation-on-free-tier).
Its standard link works, but there is no code to type.
