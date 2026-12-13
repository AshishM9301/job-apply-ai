import { describe, expect, it } from "vitest";
import pkg from "../../../package.json";
import { createServerCaller } from "./caller";

describe("system.health caller", () => {
  it("returns the public health payload", async () => {
    const caller = await createServerCaller();
    const result = await caller.system.health();

    expect(result).toEqual({
      status: "ok",
      service: "web",
      version: pkg.version,
    });
  });
});
