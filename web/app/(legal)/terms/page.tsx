import type { Metadata } from "next";
import Link from "next/link";

import { Contact, OPERATOR } from "@/components/contact";

export const metadata: Metadata = { title: "Terms" };

export default function TermsPage() {
  return (
    <>
      <h1>Terms</h1>
      <p className="lead">
        The agreement between you and {OPERATOR}, who runs SignalMind. By
        signing in you accept it, and our{" "}
        <Link href="/privacy">privacy page</Link>.
      </p>

      <h2>What you get</h2>
      <p>
        A short brief of news about AI, matched to what you tell us. This is a
        pilot: it is free, by invitation, and may change, break or end. If we
        end it, we will tell you at least [number] days before, so that you can
        export your data.
      </p>

      <h2>Check before you act</h2>
      <p>
        AI models choose, summarise and match the news. We check their work
        against quotes from the sources, but they still make mistakes, and what
        a change means for your project is an estimate. Follow the links before
        you decide something that matters. A brief is not professional advice.
      </p>

      <h2>What we ask of you</h2>
      <ul>
        <li>Be 18 or older, and use your own email address.</li>
        <li>
          Add only sources and links that you may share with us, and no secrets,
          such as passwords, in a project&rsquo;s description.
        </li>
        <li>
          Do not try to break in, to overload the service, or to reach other
          people&rsquo;s data. If you find a weakness, please write to{" "}
          <Contact />.
        </li>
        <li>Do not sell the briefs or publish them as your own service.</li>
      </ul>

      <h2>What is yours</h2>
      <p>
        What you write stays yours. You let us use it to make your briefs, and
        for nothing else. The news belongs to the people who published it, and{" "}
        <Link href="/our-sources">their terms</Link> apply when you use it.
      </p>

      <h2>YouTube</h2>
      <p>
        SignalMind uses YouTube API Services to list videos. By using that part
        you agree to{" "}
        <a href="https://www.youtube.com/t/terms">
          YouTube&rsquo;s Terms of Service
        </a>
        .
      </p>

      <h2>Leaving</h2>
      <p>
        You can delete your account at any time under{" "}
        <Link href="/settings#data">Settings</Link>. We can close it if you
        break these terms, and will say why.
      </p>

      <h2>If something goes wrong</h2>
      <p>[Warranties, limits of liability and the law that applies: lawyer.]</p>

      <h2>Contact</h2>
      <p>
        <Contact />. This version is from [date].
      </p>
    </>
  );
}
