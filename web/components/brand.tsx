/** The name with its mark: a quiet row of readings and the one that stands out. */
export function Brand() {
  return (
    <span className="brand">
      <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
        <rect x="1" y="11" width="3" height="6" />
        <rect x="6" y="9" width="3" height="8" />
        <rect x="11" y="2" width="3" height="15" className="peak" />
        <rect x="16" y="10" width="3" height="7" />
      </svg>
      SignalMind
    </span>
  );
}
