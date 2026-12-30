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

const view = { displayImage: "data:image/jpeg;base64,AAAA" };
const payload = {
  detection: { detectionToken: "t", views: { front: view, side: view, back: view } },
  review: {}, patientId: "p", patientHeightCm: "170", frontSource: "upload", sideSource: "upload", backSource: "upload",
  frontLevel: null, sideLevel: null, backLevel: null,
} as unknown as Parameters<typeof api.generateReport>[0];

it("a report saved again after a lost answer carries the same key", async () => {
  server("lost", { status: 200 }, { status: 200 });
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => (url.startsWith("data:") ? Promise.resolve(new Response("x")) : real(url, init)));
  await expect(api.generateReport(payload)).rejects.toThrow("Could not reach the server");
  await api.generateReport(payload);
  await api.generateReport(payload);
  expect(key(0)).toBeTruthy();
  expect(key(1)).toBe(key(0));
  expect(key(2)).not.toBe(key(0));
});
