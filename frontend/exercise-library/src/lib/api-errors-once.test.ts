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

const rx = { patient_id: "p", physio_notes: "n", items: [] } as unknown as Parameters<typeof api.createPrescription>[0];

it("a prescription saved again after a lost answer carries the same key, the next one a new key", async () => {
  server("lost", { status: 201 }, { status: 201 });
  await expect(api.createPrescription(rx)).rejects.toThrow("Could not reach the server");
  await api.createPrescription(rx);
  await api.createPrescription(rx);
  expect(key(0)).toBeTruthy();
  expect(key(1)).toBe(key(0));
  expect(key(2)).not.toBe(key(0));
});

it("a double click is one request and both callers can read the answer", async () => {
  server({ status: 201, body: { data: { id: "7" } } });
  const [a, b] = await Promise.all([api.createPrescription(rx), api.createPrescription(rx)]);
  expect(calls).toHaveLength(1);
  expect([a.id, b.id]).toEqual(["7", "7"]);
});

it("reads carry no key and are not joined", async () => {
  server({ status: 200, body: { data: {} } });
  await Promise.all([api.fetchMe(), api.fetchMe()]);
  expect(calls).toHaveLength(2);
  expect(key(0)).toBeNull();
});
