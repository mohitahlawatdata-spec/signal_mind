import type { Metadata } from "next";

import { SettingsForms } from "./settings-forms";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <>
      <h1>Settings</h1>
      <SettingsForms />
    </>
  );
}
