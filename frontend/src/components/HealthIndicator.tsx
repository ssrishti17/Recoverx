import { useEffect, useState } from "react";
import { getHealth } from "../api/client";
import StatusPill from "./StatusPill";

type Status = "checking" | "healthy" | "unreachable";

export default function HealthIndicator() {
  const [status, setStatus] = useState<Status>("checking");

  useEffect(() => {
    let cancelled = false;
    getHealth()
      .then(() => {
        if (!cancelled) setStatus("healthy");
      })
      .catch(() => {
        if (!cancelled) setStatus("unreachable");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (status === "checking") {
    return <StatusPill label="checking API…" tone="neutral" />;
  }
  if (status === "unreachable") {
    return <StatusPill label="API unreachable" tone="risk" />;
  }
  return <StatusPill label="API healthy" tone="safe" />;
}
