import { readdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { describe, expect, it } from "vitest";

const srcRoot = join(process.cwd(), "src");
const clientAreas = ["components", "features", "trpc"];

function allSourceFiles(directory: string): string[] {
  const files: string[] = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...allSourceFiles(path));
    else if ([".ts", ".tsx"].includes(extname(entry.name))) files.push(path);
  }
  return files;
}

function isClientBoundary(path: string): boolean {
  const relative = path.slice(srcRoot.length).replace(/\\/g, "/");
  if (relative.startsWith("server/") || relative.endsWith(".test.ts")) return false;
  if (clientAreas.some((area) => relative.startsWith(`${area}/`))) return true;
  return (
    relative.endsWith("/page.tsx") ||
    relative === "app/providers.tsx" ||
    relative === "app/layout.tsx"
  );
}

describe("server-only AI signer boundary", () => {
  it("is not imported by a client component or bundled into the UI", () => {
    const offenders = allSourceFiles(srcRoot)
      .filter(isClientBoundary)
      .filter((path) => {
        const source = readFileSync(path, "utf8");
        return source.includes("@/server/ai") || source.includes("server/ai/");
      })
      .map((path) => path.slice(srcRoot.length));
    expect(offenders).toEqual([]);
  });
});
