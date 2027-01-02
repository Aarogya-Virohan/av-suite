import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "./api";

/** BT-B5, BT-B6 in this app's request function. */
const calls: Array<{ url: string; init: RequestInit }> = [];
type Step = { status: number; body?: unknown } | "lost";
function server(...steps: Step[]) {
  calls.length = 0;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const step = steps[Math.min(calls.length, steps.length) - 1];
    await new Promise((r) => setTimeout(r, 2));
    if (step === "lost") throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(step.body ?? { data: { id: "1" } }), { status: step.status });
  });
}
const key = (i: number) => new Headers(calls[i].init.headers).get("Idempotency-Key");
beforeEach(() => {
  const store = new Map([["token", `h.${btoa('{"sub":"u1","clinic_id":"c1"}')}.s`]]);
  const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v), removeItem: (k: string) => void store.delete(k) };
  vi.stubGlobal("localStorage", storage);
  vi.stubGlobal("window", { localStorage: storage, sessionStorage: storage, location: { pathname: "/", search: "" } });
});
afterEach(() => vi.unstubAllGlobals());

const path = "/psychosocial/settings/referral-contacts";

it("a contact saved again after a lost answer carries the same key", async () => {
  server("lost", { status: 500 }, { status: 201 }, { status: 201 });
  for (let i = 0; i < 4; i++) await api.api.post(path, { name: "A" }).catch(() => null);
  expect(key(0)).toBeTruthy();
  expect([key(1), key(2)]).toEqual([key(0), key(0)]);
  expect(key(3)).not.toBe(key(0));
});

it("a double click is one request", async () => {
  server({ status: 201, body: { data: { id: "7" } } });
  const both = await Promise.all([api.api.post(path, { name: "A" }), api.api.post(path, { name: "A" })]);
  expect(calls).toHaveLength(1);
  expect(both).toEqual([{ id: "7" }, { id: "7" }]);
});
