// @vitest-environment node
import { describe, expect, it } from "vitest";

describe("vault page module", () => {
  it("imports without any browser global being present", async () => {
    expect(typeof window).toBe("undefined");
    expect(typeof indexedDB).toBe("undefined");
    expect(typeof document).toBe("undefined");

    const page = await import("./page");
    expect(typeof page.default).toBe("function");
  });
});
