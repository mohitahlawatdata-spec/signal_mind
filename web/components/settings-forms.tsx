"use client";

import { type FormEvent, type ReactNode, useState } from "react";

import {
  changeAccount,
  getTopics,
  type Settings,
  type SkillLevel,
} from "@/lib/api";
import {
  browserTimeZone,
  formatHour,
  formatMoment,
  timeZones,
  WEEKDAYS,
} from "@/lib/time";
import { useAction, useLoad } from "@/lib/use-load";

import { Choices, Field, Submit } from "./form";
import { useSession } from "./session";
import { Show } from "./states";

type FormProps = {
  submitLabel: string;
  /** Onboarding moves on. Settings stays and says when the change applies. */
  onSaved?: () => void;
  /** More buttons next to the main one. */
  children?: ReactNode;
};

/** Saves part of the settings, for one form. */
function useSave(onSaved?: () => void) {
  const { setAccount } = useSession();
  const { busy, error, run } = useAction();
  const [done, setDone] = useState<string | null>(null);
  const save = async (change: Partial<Settings>) => {
    setDone(null);
    await run(async () => {
      const account = await changeAccount(change);
      setAccount(account);
      setDone(
        account.next_brief_at
          ? `Saved. This applies from your next brief, ${formatMoment(account.next_brief_at, account.time_zone)}.`
          : "Saved.",
      );
      onSaved?.();
    });
  };
  return { busy, error, done, save };
}

const SKILL_LEVELS: { value: SkillLevel; label: string; hint: string }[] = [
  {
    value: "beginner",
    label: "New to it",
    hint: "Explain the terms as you go",
  },
  {
    value: "intermediate",
    label: "Use it at work",
    hint: "Skip the basics",
  },
  {
    value: "advanced",
    label: "Build with it",
    hint: "Go straight to the technical detail",
  },
];

const MINUTES = [5, 10, 20, 30];

export function AboutYouForm({ submitLabel, onSaved, children }: FormProps) {
  const { account } = useSession();
  const { busy, error, done, save } = useSave(onSaved);
  const [role, setRole] = useState(account.job_role ?? "");
  const [level, setLevel] = useState(account.skill_level);
  const [minutes, setMinutes] = useState(account.minutes_per_brief);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void save({
      job_role: role,
      skill_level: level,
      minutes_per_brief: minutes,
    });
  };

  return (
    <form onSubmit={submit}>
      <Field
        label="Your role"
        hint="For example, AI engineer or product manager."
      >
        {(ids) => (
          <input
            {...ids}
            type="text"
            required
            // Spaces alone are not a role.
            pattern=".*\S.*"
            title="Say what you do"
            maxLength={100}
            autoComplete="organization-title"
            value={role}
            onChange={(event) => setRole(event.target.value)}
          />
        )}
      </Field>
      <Choices
        legend="How well do you know AI?"
        name="skill"
        options={SKILL_LEVELS}
        value={level}
        onChange={setLevel}
      />
      <Choices
        legend="Reading time for each brief"
        name="minutes"
        options={[...new Set([...MINUTES, account.minutes_per_brief])]
          .sort((a, b) => a - b)
          .map((value) => ({ value, label: `${value} min` }))}
        value={minutes}
        onChange={setMinutes}
      />
      <Submit label={submitLabel} busy={busy} error={error} done={done}>
        {children}
      </Submit>
    </form>
  );
}

export function TopicsForm({ submitLabel, onSaved, children }: FormProps) {
  const { account } = useSession();
  const { busy, error, done, save } = useSave(onSaved);
  const [topics, reload] = useLoad(getTopics);
  const [chosen, setChosen] = useState(new Set(account.topics));
  const [none, setNone] = useState(false);

  const toggle = (key: string) => {
    const next = new Set(chosen);
    if (!next.delete(key)) next.add(key);
    setChosen(next);
    setNone(false);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (chosen.size === 0) setNone(true);
    else void save({ topics: [...chosen] });
  };

  return (
    <Show state={topics} what="the topics" retry={reload}>
      {(all) => (
        <form onSubmit={submit}>
          <fieldset className="field">
            <legend>Topics to follow</legend>
            <div className="topics">
              {all.map((topic) => (
                <label key={topic.key} className="choice">
                  <input
                    type="checkbox"
                    checked={chosen.has(topic.key)}
                    onChange={() => toggle(topic.key)}
                  />
                  <span>
                    {topic.name}
                    <small>{topic.covers}</small>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <Submit
            label={submitLabel}
            busy={busy}
            error={none ? "Choose at least one topic." : error}
            done={done}
          >
            {children}
          </Submit>
        </form>
      )}
    </Show>
  );
}

export function ScheduleForm({ submitLabel, onSaved, children }: FormProps) {
  const { account } = useSession();
  const { busy, error, done, save } = useSave(onSaved);
  const [frequency, setFrequency] = useState(account.brief_frequency);
  const [weekday, setWeekday] = useState(account.brief_weekday);
  const [hour, setHour] = useState(account.brief_hour);
  // Before onboarding the saved zone is only a default, so suggest the browser's.
  const [zone, setZone] = useState(() =>
    account.onboarded ? account.time_zone : browserTimeZone(),
  );
  const [zones] = useState(() => timeZones(account.time_zone, zone));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void save({
      brief_frequency: frequency,
      brief_weekday: weekday,
      brief_hour: hour,
      time_zone: zone,
    });
  };

  return (
    <form onSubmit={submit}>
      <Choices
        legend="How often?"
        name="frequency"
        options={[
          { value: "daily", label: "Every day" },
          { value: "weekly", label: "Once a week" },
        ]}
        value={frequency}
        onChange={setFrequency}
      />
      <div className="row">
        {frequency === "weekly" && (
          <Field label="Day">
            {(ids) => (
              <select
                {...ids}
                value={weekday}
                onChange={(event) => setWeekday(Number(event.target.value))}
              >
                {WEEKDAYS.map((name, index) => (
                  <option key={name} value={index + 1}>
                    {name}
                  </option>
                ))}
              </select>
            )}
          </Field>
        )}
        <Field label="Time">
          {(ids) => (
            <select
              {...ids}
              value={hour}
              onChange={(event) => setHour(Number(event.target.value))}
            >
              {Array.from({ length: 24 }, (_, value) => (
                <option key={value} value={value}>
                  {formatHour(value)}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      <Field label="Time zone">
        {(ids) => (
          <select
            {...ids}
            value={zone}
            onChange={(event) => setZone(event.target.value)}
          >
            {zones.map((name) => (
              <option key={name} value={name}>
                {name.replaceAll("_", " ")}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Submit label={submitLabel} busy={busy} error={error} done={done}>
        {children}
      </Submit>
    </form>
  );
}
