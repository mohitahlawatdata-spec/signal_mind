"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import type { FormEvent } from "react";

import { countChanges } from "@/components/brief";
import { Kicker } from "@/components/event";
import { Field } from "@/components/form";
import { Pages } from "@/components/pages";
import { Empty } from "@/components/states";
import {
  type Choice,
  type FoundEvent,
  getFilters,
  getPastBriefs,
  type PastBrief,
  searchEvents,
} from "@/lib/api";
import { formatDay } from "@/lib/time";
import { useLoad } from "@/lib/use-load";

const FIELDS = ["q", "topic", "source", "project", "since", "until", "saved"];

/** Past briefs, or the changes in them that match the search in the address. */
export function Past() {
  const router = useRouter();
  const given = useSearchParams();
  const search = new URLSearchParams();
  for (const field of FIELDS) {
    const value = given.get(field)?.trim();
    if (value) search.set(field, value);
  }
  const query = search.toString();

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const next = new URLSearchParams();
    for (const [name, value] of new FormData(event.currentTarget)) {
      if (typeof value === "string" && value.trim()) {
        next.set(name, value.trim());
      }
    }
    // In the address, so that "back" returns to the results.
    router.push(next.size > 0 ? `/past?${next}` : "/past");
  };

  return (
    <>
      <h1>Past briefs</h1>
      <SearchForm key={query} search={search} onSubmit={submit} />
      {query ? <Results key={query} query={query} /> : <Briefs />}
    </>
  );
}

function SearchForm({
  search,
  onSubmit,
}: {
  search: URLSearchParams;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  const [filters] = useLoad(getFilters);
  const { topics, sources, projects } =
    filters.status === "ready"
      ? filters.data
      : { topics: [], sources: [], projects: [] };
  const used = FIELDS.slice(1).filter((field) => search.has(field)).length;
  const pick = (label: string, name: string, all: Choice[]) => (
    <Field label={label}>
      {(ids) => (
        <select
          {...ids}
          // The choices arrive later, and only then can one be selected.
          key={all.length}
          name={name}
          defaultValue={search.get(name) ?? ""}
        >
          <option value="">Any</option>
          {all.map((choice) => (
            <option key={choice.value} value={choice.value}>
              {choice.name}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
  return (
    <form role="search" onSubmit={onSubmit}>
      <div className="search">
        <input
          type="text"
          name="q"
          aria-label="Search your briefs"
          placeholder="Search your briefs"
          enterKeyHint="search"
          maxLength={200}
          defaultValue={search.get("q") ?? ""}
        />
        <button type="submit" className="button primary">
          Search
        </button>
      </div>
      <details className="filters" open={used > 0}>
        <summary>Filters{used > 0 && ` (${used} on)`}</summary>
        <div className="row">
          {pick("Topic", "topic", topics)}
          {pick("Source", "source", sources)}
          {pick("Project", "project", projects)}
        </div>
        <div className="row dates">
          <Field label="From">
            {(ids) => (
              <input
                {...ids}
                type="date"
                name="since"
                defaultValue={search.get("since") ?? ""}
              />
            )}
          </Field>
          <Field label="To">
            {(ids) => (
              <input
                {...ids}
                type="date"
                name="until"
                defaultValue={search.get("until") ?? ""}
              />
            )}
          </Field>
        </div>
        <label className="choice">
          <input
            type="checkbox"
            name="saved"
            value="true"
            defaultChecked={search.has("saved")}
          />
          Only what I saved
        </label>
      </details>
    </form>
  );
}

function Results({ query }: { query: string }) {
  return (
    <section aria-labelledby="results">
      <h2 id="results">Results</h2>
      <p>
        <Link href="/past">Clear the search</Link>
      </p>
      <Pages<FoundEvent>
        what="the results"
        load={async (page) => {
          const { results, more } = await searchEvents(query, page);
          return { items: results, more };
        }}
        empty={<p>Nothing in your briefs matches this.</p>}
      >
        {(event) => (
          <li key={event.event_id}>
            <div className="grow">
              <Kicker event={event} />
              <h3>
                <Link href={`/events/view?id=${event.event_id}`}>
                  {event.title}
                </Link>
              </h3>
              <p>{event.what_changed}</p>
              <p className="quiet">
                {formatDay(event.brief_date)}
                {event.saved && " · Saved"}
              </p>
            </div>
          </li>
        )}
      </Pages>
    </section>
  );
}

function Briefs() {
  return (
    <Pages<PastBrief>
      what="your past briefs"
      load={async (_page, last) => {
        const { briefs, more } = await getPastBriefs(last?.brief_date);
        return { items: briefs, more };
      }}
      empty={
        <Empty title="No briefs yet">
          <p>Each brief stays here after its day.</p>
        </Empty>
      }
    >
      {(brief) => (
        <li key={brief.id}>
          <div className="grow">
            <h2>
              <Link href={`/briefs/view?id=${brief.id}`}>
                {formatDay(brief.brief_date)}
              </Link>
            </h2>
            {brief.titles.length === 0 ? (
              <p className="quiet">{countChanges(0)}</p>
            ) : (
              <ul className="titles">
                {brief.titles.map((title, index) => (
                  <li key={index}>{title}</li>
                ))}
              </ul>
            )}
          </div>
        </li>
      )}
    </Pages>
  );
}
