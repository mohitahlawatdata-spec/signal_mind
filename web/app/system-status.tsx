"use client";

import { useEffect, useState } from "react";

import { getHealth } from "@/lib/api";

const MESSAGES = {
  checking: "Checking the system…",
  ok: "All systems are working.",
  database: "The API is running, but it cannot reach the database.",
  unreachable: "The API cannot be reached.",
};

export function SystemStatus() {
  const [state, setState] = useState<keyof typeof MESSAGES>("checking");

  useEffect(() => {
    let current = true;
    getHealth()
      .then((health) => (health.status === "ok" ? "ok" : "database"))
      .catch(() => "unreachable" as const)
      .then((next) => {
        if (current) setState(next);
      });
    return () => {
      current = false;
    };
  }, []);

  return <p role="status">{MESSAGES[state]}</p>;
}
