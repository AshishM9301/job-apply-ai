// @vitest-environment node
import {
  mkdirSync,
  readdirSync,
  readFileSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const repoRoot = resolve(process.cwd(), "../..");
const forbiddenImport = /(@applysmart\/encryption|packages\/encryption)/;

function sourceFiles(root: string): string[] {
  if (!statSync(root, { throwIfNoEntry: false })) return [];
  const result: string[] = [];
  for (const entry of readdirSync(root, { withFileTypes: true })) {
    const path = join(root, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "node_modules" || entry.name === "__pycache__") continue;
      result.push(...sourceFiles(path));
    } else if (/\.(ts|tsx|js|jsx|py|mjs|cjs)$/.test(entry.name)) {
      result.push(path);
    }
  }
  return result;
}

function suspiciousImports(roots: string[]): string[] {
  const hits: string[] = [];
  for (const root of roots) {
    for (const file of sourceFiles(root)) {
      const text = readFileSync(file, "utf8");
      if (forbiddenImport.test(text)) hits.push(file);
    }
  }
  return hits;
}

describe("client-only boundary", () => {
  it("no server source imports the encryption package", () => {
    const roots = [
      join(repoRoot, "apps/web/src/server"),
      join(repoRoot, "apps/web/src/app/api"),
      join(repoRoot, "services/ai/src"),
      join(repoRoot, "services/ai/evals"),
    ];
    expect(suspiciousImports(roots)).toEqual([]);
  });

  it("the scanner detects a seeded negative fixture", () => {
    const dir = join(tmpdir(), `applysmart-boundary-${Date.now()}`);
    mkdirSync(dir, { recursive: true });
    const file = join(dir, "fixture.ts");
    writeFileSync(file, 'import { createVault } from "@applysmart/encryption";\n');
    expect(suspiciousImports([dir])).toEqual([file]);
  });

  it("declares no install lifecycle scripts", () => {
    const pkg = JSON.parse(readFileSync(join(repoRoot, "packages/encryption/package.json"), "utf8"));
    for (const script of ["preinstall", "install", "postinstall"]) {
      expect(pkg.scripts[script]).toBeUndefined();
    }
  });
});

describe("static no-network/no-storage/no-logging scan", () => {
  it("package source contains none of the forbidden APIs", () => {
    const forbidden = [
      "fetch(",
      "XMLHttpRequest",
      "WebSocket",
      "sendBeacon",
      "EventSource",
      "localStorage",
      "sessionStorage",
      "indexedDB",
      "console.",
      "process.env",
    ];
    for (const file of sourceFiles(join(repoRoot, "packages/encryption/src"))) {
      const text = readFileSync(file, "utf8");
      for (const token of forbidden) {
        expect(text.includes(token), `${file} contains ${token}`).toBe(false);
      }
    }
  });
});
