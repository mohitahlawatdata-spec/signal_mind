import type { ReactNode } from "react";

import { RequireAccount } from "@/components/session";
import { Shell } from "@/components/shell";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <RequireAccount>
      <Shell>{children}</Shell>
    </RequireAccount>
  );
}
