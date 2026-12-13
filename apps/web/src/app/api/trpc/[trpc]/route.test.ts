import { describe, expect, it } from "vitest";
import { GET } from "./route";

function trpcRequest(path: string) {
  return new Request(`http://localhost:3000/api/trpc/${path}`);
}

describe("tRPC HTTP endpoint", () => {
  it("serves system.health", async () => {
    const response = await GET(trpcRequest("system.health"));

    expect(response.status).toBe(200);
    const body = await response.json();
    expect(body.result.data).toMatchObject({
      status: "ok",
      service: "web",
    });
    expect(typeof body.result.data.version).toBe("string");
  });

  it("returns NOT_FOUND for an unknown procedure without a stack trace", async () => {
    const response = await GET(trpcRequest("does.not.exist"));

    expect(response.status).toBe(404);
    const body = await response.json();
    const error = body.error.json ?? body.error;
    expect(error.data.code).toBe("NOT_FOUND");
    expect(JSON.stringify(body)).not.toContain("stack");
    expect(JSON.stringify(body)).not.toContain("at ");
  });
});
