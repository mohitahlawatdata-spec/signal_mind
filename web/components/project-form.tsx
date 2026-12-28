"use client";

import { type FormEvent, type ReactNode, useRef, useState } from "react";

import { type Project, saveProject } from "@/lib/api";
import { useAction } from "@/lib/use-load";

import { Field, Submit } from "./form";

type Row = { key: number; name: string; version: string };

export function ProjectForm({
  project,
  submitLabel,
  onSaved,
  children,
}: {
  /** Leave out for a new project. */
  project?: Project;
  submitLabel: string;
  onSaved: (project: Project) => void;
  children?: ReactNode;
}) {
  const { busy, error, run } = useAction();
  const [name, setName] = useState(project?.name ?? "");
  const [goal, setGoal] = useState(project?.goal ?? "");
  const [constraints, setConstraints] = useState(project?.constraints ?? "");
  const [environment, setEnvironment] = useState(project?.environment ?? "");
  const [rows, setRows] = useState<Row[]>(() =>
    (project?.components.length
      ? project.components
      : [{ name: "", version: null }]
    ).map((component, key) => ({
      key,
      name: component.name,
      version: component.version ?? "",
    })),
  );
  const nextKey = useRef(rows.length);
  const addButton = useRef<HTMLButtonElement>(null);

  const change = (key: number, part: Partial<Row>) =>
    setRows(rows.map((row) => (row.key === key ? { ...row, ...part } : row)));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const saved = await saveProject(project?.id ?? null, {
        name,
        goal,
        constraints,
        environment,
        components: rows
          .filter((row) => row.name.trim() || row.version.trim())
          .map((row) => ({ name: row.name, version: row.version })),
      });
      onSaved(saved);
    });
  };

  return (
    <form onSubmit={submit}>
      <Field label="Name">
        {(ids) => (
          <input
            {...ids}
            type="text"
            required
            maxLength={120}
            autoComplete="off"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        )}
      </Field>
      <Field label="Goal" hint="What should it do, and for whom?">
        {(ids) => (
          <textarea
            {...ids}
            required
            rows={3}
            maxLength={2000}
            value={goal}
            onChange={(event) => setGoal(event.target.value)}
          />
        )}
      </Field>
      <fieldset className="field">
        <legend>What it is built with</legend>
        <p className="hint">
          Models, libraries and services. With a version, we can tell you when a
          change affects the one you use.
        </p>
        {rows.map((row, index) => (
          <div className="component" key={row.key}>
            <input
              type="text"
              aria-label={`Component ${index + 1}`}
              placeholder="PostgreSQL"
              maxLength={120}
              autoCapitalize="none"
              autoComplete="off"
              // A version alone cannot be matched to anything.
              required={row.version.trim() !== ""}
              value={row.name}
              onChange={(event) =>
                change(row.key, { name: event.target.value })
              }
            />
            <input
              type="text"
              aria-label={`Version of component ${index + 1}`}
              placeholder="17"
              maxLength={60}
              autoCapitalize="none"
              autoComplete="off"
              value={row.version}
              onChange={(event) =>
                change(row.key, { version: event.target.value })
              }
            />
            <button
              type="button"
              className="button"
              aria-label={`Remove component ${index + 1}`}
              onClick={() => {
                setRows(rows.filter((other) => other.key !== row.key));
                // This button is about to go, so move the keyboard somewhere useful.
                addButton.current?.focus();
              }}
            >
              Remove
            </button>
          </div>
        ))}
        <button
          ref={addButton}
          type="button"
          className="button"
          disabled={rows.length >= 50}
          onClick={() =>
            setRows([
              ...rows,
              { key: nextKey.current++, name: "", version: "" },
            ])
          }
        >
          Add a component
        </button>
      </fieldset>
      <Field
        label="Limits"
        hint="Budget, languages, rules you must follow."
        optional
      >
        {(ids) => (
          <textarea
            {...ids}
            rows={2}
            maxLength={2000}
            value={constraints}
            onChange={(event) => setConstraints(event.target.value)}
          />
        )}
      </Field>
      <Field label="Where it runs" hint="Like one server on AWS." optional>
        {(ids) => (
          <textarea
            {...ids}
            rows={2}
            maxLength={2000}
            value={environment}
            onChange={(event) => setEnvironment(event.target.value)}
          />
        )}
      </Field>
      <Submit label={submitLabel} busy={busy} error={error}>
        {children}
      </Submit>
    </form>
  );
}
