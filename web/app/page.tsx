import { SystemStatus } from "./system-status";

export default function HomePage() {
  return (
    <main>
      <h1>SignalMind</h1>
      <p>A short daily brief of what changed in AI, with sources.</p>
      <SystemStatus />
    </main>
  );
}
