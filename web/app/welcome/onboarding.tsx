"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useRef, useSyncExternalStore } from "react";

import { Brand } from "@/components/brand";
import { ProjectForm } from "@/components/project-form";
import { useSession } from "@/components/session";
import {
  AboutYouForm,
  ScheduleForm,
  TopicsForm,
} from "@/components/settings-forms";
import { Sources } from "@/components/sources";
import { Show } from "@/components/states";
import { type Account, finishOnboarding, getProjects } from "@/lib/api";
import { useAction, useLoad } from "@/lib/use-load";

const STEPS = ["you", "topics", "sources", "schedule", "project"] as const;
type Step = (typeof STEPS)[number];

const TITLES: Record<Step, { title: string; lead: string }> = {
  you: {
    title: "First, a little about you",
    lead: "This decides how much we explain and how long each brief is.",
  },
  topics: {
    title: "What do you want to keep up with?",
    lead: "Pick a few. You can change them at any time.",
  },
  sources: {
    title: "Where should we look?",
    lead: "Follow the sources you trust, or add your own. You can skip this.",
  },
  schedule: {
    title: "When should your brief arrive?",
    lead: "It comes by email, and stays here to read later.",
  },
  project: {
    title: "What are you building?",
    lead: "Your brief can then say which changes affect it. You can also do this later.",
  },
};

/** The step is in the address, so the browser's Back button goes one step back. */
function useStep(account: Account): Step {
  const hash = useSyncExternalStore(
    (changed) => {
      window.addEventListener("hashchange", changed);
      return () => window.removeEventListener("hashchange", changed);
    },
    () => window.location.hash.slice(1),
    () => "",
  );
  // Never past the answers that a brief needs, whatever the address says.
  if (!account.job_role) return "you";
  if (account.topics.length === 0) return hash === "you" ? "you" : "topics";
  return STEPS.find((step) => step === hash) ?? "sources";
}

export function Onboarding() {
  const { account, setAccount } = useSession();
  const router = useRouter();
  const step = useStep(account);
  const position = STEPS.indexOf(step);
  const heading = useRef<HTMLHeadingElement>(null);
  const finishing = useAction();

  useEffect(() => {
    if (account.onboarded) router.replace("/");
  }, [account.onboarded, router]);

  // Each step replaces the page, so start again at its top.
  const shown = useRef(step);
  useEffect(() => {
    if (shown.current === step) return;
    shown.current = step;
    window.scrollTo(0, 0);
    heading.current?.focus();
  }, [step]);

  const next = () => {
    window.location.hash = STEPS[position + 1] ?? "";
  };
  const finish = () =>
    finishing.run(async () => setAccount(await finishOnboarding()));

  const back = position > 0 && (
    <a className="button" href={`#${STEPS[position - 1]}`}>
      Back
    </a>
  );
  const forms: Record<Step, ReactNode> = {
    you: <AboutYouForm submitLabel="Continue" onSaved={next} />,
    topics: (
      <TopicsForm submitLabel="Continue" onSaved={next}>
        {back}
      </TopicsForm>
    ),
    sources: (
      <>
        <Sources />
        <div className="actions steps">
          <button type="button" className="button primary" onClick={next}>
            Continue
          </button>
          {back}
        </div>
      </>
    ),
    schedule: (
      <ScheduleForm submitLabel="Continue" onSaved={next}>
        {back}
      </ScheduleForm>
    ),
    project: (
      <FirstProject onSaved={finish}>
        {finishing.error && (
          <p className="error" role="alert">
            {finishing.error}
          </p>
        )}
        <button
          type="button"
          className="button"
          disabled={finishing.busy}
          onClick={finish}
        >
          Finish without a project
        </button>
        {back}
      </FirstProject>
    ),
  };

  return (
    <main className="welcome">
      <Brand />
      <p className="progress">
        Step {position + 1} of {STEPS.length}
      </p>
      <progress
        max={STEPS.length}
        value={position + 1}
        aria-label="Setup progress"
      />
      <h1 ref={heading} tabIndex={-1}>
        {TITLES[step].title}
      </h1>
      <p className="lead">{TITLES[step].lead}</p>
      {forms[step]}
    </main>
  );
}

function FirstProject({
  onSaved,
  children,
}: {
  onSaved: () => void;
  children: ReactNode;
}) {
  const [projects, reload] = useLoad(getProjects);
  return (
    <Show state={projects} what="your projects" retry={reload}>
      {([first]) => (
        // Coming back to this step changes the project instead of adding a second one.
        <ProjectForm
          project={first}
          submitLabel="Save and finish"
          onSaved={onSaved}
        >
          {children}
        </ProjectForm>
      )}
    </Show>
  );
}
