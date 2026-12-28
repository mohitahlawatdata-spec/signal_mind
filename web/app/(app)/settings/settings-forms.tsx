"use client";

import { EmailSwitch } from "@/components/email-switch";
import { useSession } from "@/components/session";
import {
  AboutYouForm,
  ScheduleForm,
  TopicsForm,
} from "@/components/settings-forms";
import { signOut } from "@/lib/auth";

import { YourData } from "./your-data";

export function SettingsForms() {
  const { account } = useSession();
  return (
    <>
      <section aria-labelledby="when">
        <h2 id="when">When your brief arrives</h2>
        <ScheduleForm submitLabel="Save times" />
      </section>
      <section aria-labelledby="topics">
        <h2 id="topics">Topics</h2>
        <TopicsForm submitLabel="Save topics" />
      </section>
      <section aria-labelledby="you">
        <h2 id="you">About you</h2>
        <AboutYouForm submitLabel="Save details" />
      </section>
      <section aria-labelledby="emails">
        <h2 id="emails">Email</h2>
        <EmailSwitch />
      </section>
      <section aria-labelledby="account">
        <h2 id="account">Account</h2>
        <p>
          Signed in as <strong>{account.email}</strong>
        </p>
        <button type="button" className="button" onClick={signOut}>
          Sign out
        </button>
      </section>
      <section aria-labelledby="data">
        <h2 id="data">Your data</h2>
        <YourData />
      </section>
    </>
  );
}
