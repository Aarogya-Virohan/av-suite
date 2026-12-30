import { afterEach, expect, it, vi } from "vitest";
import * as api from "./api";

afterEach(() => vi.unstubAllGlobals());

it("an answer without words never shows a status number (BT-D6)", async () => {
  for (const status of [400, 403, 404, 500, 502]) {
    vi.stubGlobal("fetch", async () => new Response("Internal Server Error", { status }));
    const err = await api.publicApi.get("/x").catch((e: Error) => e);
    expect((err as Error).message).not.toMatch(/\d/);
    expect((err as Error).message).toMatch(/\.$/);
  }
});
