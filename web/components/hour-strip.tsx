/** A day as 24 marks, with the brief's hour raised. The text beside it says the same. */
export function HourStrip({ hour }: { hour: number }) {
  return (
    <svg className="hours" viewBox="0 0 240 40" aria-hidden="true">
      {Array.from({ length: 24 }, (_, mark) => {
        const height = mark === hour ? 38 : mark % 6 === 0 ? 14 : 8;
        return (
          <rect
            key={mark}
            x={mark * 10 + 3}
            y={40 - height}
            width="4"
            height={height}
            className={mark === hour ? "peak" : undefined}
          />
        );
      })}
    </svg>
  );
}
