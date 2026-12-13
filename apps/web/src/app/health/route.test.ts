import { describe, expect, it } from "vitest";
import pkg from "../../../package.json";
import { GET } from "./route";

describe("GET /health", () => {
  it("returns the public health payload with no-store caching", async () => {
    const response = GET();

    expect(response.status).toBe(200);
    expect(response.headers.get("cache-control")).toBe("no-store");

    const body = await response.json();
    expect(body).toEqual({
      status: "ok",
      service: "web",
      version: pkg.version,
    });
    expect(Object.keys(body).sort()).toEqual(["service", "status", "version"]);
  });

  it("does not expose internal details", async () => {
    const body = await GET().json();
    const serialized = JSON.stringify(body).toLowerCase();

    for (const forbidden of [
      "node_env",
      "node_modules",
      "stack",
      "uptime",
      "hostname",
      "memoryusage",
      "git",
      "sha",
      "session",
      "cookie",
    ]) {
      expect(serialized).not.toContain(forbidden);
    }
  });
});
