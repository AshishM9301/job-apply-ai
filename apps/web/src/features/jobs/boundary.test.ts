import { readdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { describe, expect, it } from "vitest";

const root = join(process.cwd(), "src", "features", "jobs");

function files(directory: string): string[] {
  const result: string[] = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) result.push(...files(full));
    else if ([".ts", ".tsx"].includes(extname(entry.name))) result.push(full);
  }
  return result;
}

describe("client jobs feature boundary", () => {
  it("contains no server, network, cookie, or browser-storage access", () => {
    const banned = [
      "@/server/",
      "server/",
      "next/headers",
      "server-only",
      "document.cookie",
      "localStorage",
      "sessionStorage",
      "fetch(",
      "XMLHttpRequest",
      "console.",
      "process.env",
    ];
    const sources = files(root).filter(
      (path) => !path.endsWith(".test.ts") && !path.endsWith(".test.tsx"),
    );
    expect(sources.length).toBeGreaterThan(0);
    for (const path of sources) {
      const text = readFileSync(path, "utf8");
      for (const token of banned) {
        expect(text.includes(token), `${path} contains ${token}`).toBe(false);
      }
    }
  });
});
