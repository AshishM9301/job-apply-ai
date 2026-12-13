"use client";

import { trpc } from "@/trpc/react";

export function HealthStatus() {
  const { data, isError } = trpc.system.health.useQuery();

  let message = "Checking service status...";
  if (isError) {
    message = "Service status unavailable.";
  } else if (data) {
    message = `Service status: ${data.status} (version ${data.version})`;
  }

  return (
    <p aria-live="polite" className="text-sm">
      {message}
    </p>
  );
}
