"use client";

import { type ReactNode, useId, useState } from "react";

/** A label, an optional hint and one control, connected for screen readers. */
export function Field({
  label,
  hint,
  optional,
  children,
}: {
  label: string;
  hint?: ReactNode;
  optional?: boolean;
  children: (ids: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>
        {label}
        {optional && <span className="optional"> (optional)</span>}
      </label>
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      {children({ id, ...(hint && { "aria-describedby": `${id}-hint` }) })}
    </div>
  );
}

/** One choice out of a few, all visible. */
export function Choices<T extends string | number>({
  legend,
  name,
  options,
  value,
  onChange,
}: {
  legend: string;
  name: string;
  options: { value: T; label: string; hint?: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="field">
      <legend>{legend}</legend>
      <div className="choices">
        {options.map((option) => (
          <label key={option.value} className="choice">
            <input
              type="radio"
              name={name}
              checked={option.value === value}
              onChange={() => onChange(option.value)}
            />
            <span>
              {option.label}
              {option.hint && <small>{option.hint}</small>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** The end of a form: its button, and how the last try went. */
export function Submit({
  label,
  busy,
  error,
  done,
  children,
}: {
  label: string;
  busy: boolean;
  error: string | null;
  /** What to say after it worked. */
  done?: string | null;
  children?: ReactNode;
}) {
  // Messages come above the button: below it, a phone's navigation could cover them.
  return (
    <div className="submit">
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <p className="done" role="status">
        {!busy && !error && done}
      </p>
      <div className="actions">
        <button type="submit" className="button primary" disabled={busy}>
          {busy ? "One moment…" : label}
        </button>
        {children}
      </div>
    </div>
  );
}

/** A button for something that cannot be undone: it asks once, in its own place. */
export function SureButton({
  label,
  ask,
  subject,
  disabled,
  onSure,
}: {
  label: string;
  /** The label of the second press, like "Yes, drop it". */
  ask: string;
  /** What it is about, for screen readers. */
  subject: string;
  disabled: boolean;
  onSure: () => void;
}) {
  const [asking, setAsking] = useState(false);
  return (
    <button
      type="button"
      className={asking ? "button danger" : "button"}
      disabled={disabled}
      aria-label={`${asking ? ask : label}: ${subject}`}
      onClick={() => {
        if (asking) onSure();
        setAsking(!asking);
      }}
      onBlur={() => setAsking(false)}
    >
      {asking ? ask : label}
    </button>
  );
}
