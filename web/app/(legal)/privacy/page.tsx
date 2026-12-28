import type { Metadata } from "next";
import Link from "next/link";

import { Contact, OPERATOR } from "@/components/contact";

export const metadata: Metadata = { title: "Privacy" };

export default function PrivacyPage() {
  return (
    <>
      <h1>Privacy</h1>
      <p className="lead">
        What SignalMind keeps about you, who else sees it, and how to take it
        away or delete it.
      </p>
      <p>
        SignalMind is run by {OPERATOR}, who is responsible for your data. Write
        to <Contact /> about anything on this page.
      </p>

      <h2>What we keep</h2>
      <ul>
        <li>
          <strong>Your email address</strong>, and when you signed in.
        </li>
        <li>
          <strong>What you tell us:</strong> your role, how experienced you are,
          your time zone and brief times, the topics and sources you follow,
          your projects and what they are built with, and links and notes you
          save.
        </li>
        <li>
          <strong>Your briefs,</strong> what we said each change may mean for
          your projects, and your ratings and decisions.
        </li>
        <li>
          <strong>Whether each email arrived,</strong> bounced or was marked as
          spam.
        </li>
        <li>
          <strong>The days you opened a brief or a change here,</strong> but not
          which one. It tells us whether SignalMind is worth coming back to.
        </li>
      </ul>
      <p>
        We use this to make your briefs, to send them, and to measure in totals
        how good they are. We do not sell it, show you ads, or use it to train
        AI models. Our pages and emails have no trackers. We set no cookies:
        your browser keeps your sign-in in its own storage until you sign out.
      </p>

      <h2>Who else sees it</h2>
      <ul>
        <li>
          <strong>Our reviewer.</strong> During the pilot, one person on our
          side reads briefs before they are sent. They see your email address,
          your role, and the brief with what it says about your projects.
        </li>
        <li>
          <strong>Anthropic,</strong> in the United States, whose AI model
          judges what a change means for you. It gets your role, your experience
          and your projects, but not your name or email address. Under its
          business terms it does not train on this. It deletes it within 30
          days, or later if its safety checks flag it.
        </li>
        <li>
          <strong>Supabase,</strong> which holds the database and signs you in,
          and <strong>Render,</strong> which runs the site. Both keep our data
          in Singapore. Their technical logs can hold your network address.
        </li>
        <li>
          <strong>Resend,</strong> in the United States, which sends the emails.
          It keeps each one for up to 30 days, and in its backups for 7 more.
        </li>
        <li>
          <strong>Sentry,</strong> which tells us about errors. We leave out
          texts and addresses.
        </li>
      </ul>
      <p>
        We also give data to the authorities if the law makes us. [Transfers
        outside India or the reader&rsquo;s country: for the lawyer.]
      </p>

      <h2>YouTube</h2>
      <p>
        If you follow a YouTube channel, we list its new videos. For that we use
        YouTube API Services, which come under the{" "}
        <a href="https://policies.google.com/privacy">Google Privacy Policy</a>{" "}
        and <a href="https://www.youtube.com/t/terms">YouTube&rsquo;s terms</a>.
        We ask YouTube about the channel and never tell it who follows it. We
        have no access to your Google account. We delete what we got from
        YouTube within 30 days.
      </p>

      <h2>How long we keep it</h2>
      <p>
        Until you delete it, or your account. Backups of the database are gone 7
        days later, and emails at Resend within 37 days. What stays is what each
        AI call cost, with nothing that says it was for you.
      </p>

      <h2>What you can do</h2>
      <ul>
        <li>
          <strong>Get a copy, or delete everything,</strong> under{" "}
          <Link href="/settings#data">Settings</Link>. Both work at once.
        </li>
        <li>
          <strong>Correct it</strong> in Settings and on the page of each
          project.
        </li>
        <li>
          <strong>Stop the emails</strong> with the link at the end of each one.
        </li>
        <li>
          <strong>Ask or complain.</strong> Write to <Contact />. We answer
          within [number] days. You can also complain to [authority: for the
          lawyer].
        </li>
      </ul>

      <h2>Children</h2>
      <p>SignalMind is for people who are 18 or older.</p>

      <h2>Changes</h2>
      <p>
        We will email you before a change that matters. This version is from
        [date].
      </p>
    </>
  );
}
