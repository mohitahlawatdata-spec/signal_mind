import type { Metadata } from "next";

import { Contact } from "@/components/contact";

export const metadata: Metadata = { title: "Where the news comes from" };

export default function OurSourcesPage() {
  return (
    <>
      <h1>Where the news comes from</h1>
      <p className="lead">
        We use only official feeds and APIs, link to the original every time,
        and copy no more than its publisher allows.
      </p>

      <h2>GitHub</h2>
      <p>
        Release notes of open source projects, through GitHub&rsquo;s API. We
        keep their text, and show a summary with short quotes. Each belongs to
        the people who wrote it.{" "}
        <a href="https://docs.github.com/en/site-policy/github-terms/github-terms-of-service">
          GitHub&rsquo;s terms
        </a>
      </p>

      <h2>arXiv</h2>
      <p>
        Titles, authors and abstracts of papers. We never store the papers.
        Thank you to arXiv for use of its open access interoperability. arXiv
        has not reviewed or approved SignalMind.{" "}
        <a href="https://info.arxiv.org/help/api/tou.html">
          arXiv&rsquo;s terms
        </a>
      </p>

      <h2>Hugging Face</h2>
      <p>
        Facts about models that many people are looking at, and the
        authors&rsquo; abstracts of papers.{" "}
        <a href="https://huggingface.co/terms-of-service">
          Hugging Face&rsquo;s terms
        </a>
      </p>

      <h2>YouTube</h2>
      <p>
        New videos of the channels you follow, through YouTube API Services: the
        title, the channel, the date and a link. No AI model reads them, they
        are not ranked, and we delete them within 30 days.{" "}
        <a href="https://www.youtube.com/t/terms">YouTube&rsquo;s terms</a> and{" "}
        <a href="https://policies.google.com/privacy">
          Google&rsquo;s privacy policy
        </a>
      </p>

      <h2>Sources that readers add</h2>
      <p>
        We read the terms of each feed or repository before we collect anything
        from it.
      </p>

      <h2>If you publish something we use</h2>
      <p>
        Write to <Contact /> to have it corrected or removed. None of these
        services or publishers supports or endorses SignalMind.
      </p>
    </>
  );
}
