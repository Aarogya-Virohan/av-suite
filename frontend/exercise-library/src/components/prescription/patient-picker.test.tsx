import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPrescription, searchPatients } from "@/lib/api";
import { PATIENTS, searchPatients as serve, tag, type FakePatient } from "@/lib/fake-patient-server";
import { createHistoryLoader } from "@/lib/latest-history";
import {
  createPatientSearcher,
  formatPatientNumber,
  INITIAL_SEARCH,
  isFresh,
  keyAction,
  type SearchState,
} from "@/lib/patient-search";
import { PatientPicker, PatientResults } from "./PatientPicker";

const caseId = (n: number | null | undefined) => formatPatientNumber(n, "Asha Spine Care", "ASC");

let patients: FakePatient[] = PATIENTS;
let fail: number | null = null;
let held: (() => void)[] | null = null;
const calls: { url: string; signal?: AbortSignal | null; body?: string }[] = [];

beforeEach(() => {
  patients = PATIENTS;
  fail = null;
  held = null;
  calls.length = 0;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    calls.push({ url: url.split("/api/v1")[1], signal: init.signal, body: init.body as string });
    if (held) await new Promise<void>((release) => held!.push(release));
    if (fail) return new Response(JSON.stringify({ detail: "boom" }), { status: fail });
    if (init.method === "POST") return new Response(JSON.stringify({ data: { id: "rx1" } }), { status: 201 });
    const params = Object.fromEntries(new URL(url).searchParams);
    return new Response(JSON.stringify(serve(patients, params).data), { status: 200 });
  });
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** The searcher the picker uses, against the fake server. */
function picker() {
  let state: SearchState = INITIAL_SEARCH;
  let text = "";
  const searcher = createPatientSearcher(searchPatients, (next) => (state = next));
  const type = (value: string) => {
    text = value;
    searcher.type(value);
  };
  const wait = () => vi.advanceTimersByTimeAsync(250);
  const key = (name: string, marked: string | null = null) => keyAction(name, state, text, marked);
  return { type, wait, key, searcher, state: () => state, text: () => text };
}

const open = async () => {
  const p = picker();
  p.type("");
  await vi.advanceTimersByTimeAsync(0);
  return p;
};

describe("the request", () => {
  it("opens on the newest 20 of 103, without search", async () => {
    const p = await open();
    expect(calls[0].url).toBe("/patients?page=1&page_size=20&sort=created&order=desc");
    expect(p.state().patients).toHaveLength(20);
    expect(p.state().total).toBe(103);
  });

  it.each(["Oldest Zaveri", "9812300001", "+91 98123 00001", "ASC-000001", " asc  1 "])(
    'finds the oldest by "%s" and saves that patient',
    async (text) => {
      const p = await open();
      p.type(text);
      await p.wait();
      const action = p.key("Enter");
      expect(action).toMatchObject({ type: "choose", patient: { id: "p1" } });
      if (action.type !== "choose") return;
      await createPrescription({ patient_id: action.patient.id, items: [] });
      expect(JSON.parse(calls.at(-1)!.body!).patient_id).toBe("p1");
    }
  );

  it("waits 250 ms after typing, one request per pause", async () => {
    const p = await open();
    p.type("Ol");
    await vi.advanceTimersByTimeAsync(200);
    p.type("Old");
    await vi.advanceTimersByTimeAsync(249);
    expect(calls).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(calls).toHaveLength(2);
    expect(calls[1].url).toContain("search=Old&");
  });
});

describe("choosing", () => {
  it("nobody on open + Enter, nor with many matches", async () => {
    const p = await open();
    expect(p.key("Enter")).toEqual({ type: "none" });
    p.type("Asha Rao");
    await p.wait();
    expect(p.state().total).toBe(2);
    expect(p.key("Enter")).toEqual({ type: "none" });
  });

  it("arrows mark the first row first, by id", async () => {
    const p = await open();
    expect(p.key("ArrowUp")).toEqual({ type: "mark", id: "p103" });
    expect(p.key("ArrowDown", "p103")).toEqual({ type: "mark", id: "p102" });
    expect(p.key("Enter", "p102")).toMatchObject({ type: "choose", patient: { id: "p102" } });
    // The mark stays on the patient when the rows move.
    const moved = { ...p.state(), patients: [...p.state().patients].reverse() };
    expect(keyAction("Enter", moved, "", "p102")).toMatchObject({ patient: { id: "p102" } });
  });

  it("old rows choose nobody while slow, and a late older answer never replaces a newer one", async () => {
    const p = await open();
    held = [];
    p.type("Asha");
    expect(p.key("Enter", "p103")).toEqual({ type: "none" });
    await p.wait();
    expect(isFresh(p.state(), p.text())).toBe(false);
    expect(p.key("Enter", "p103")).toEqual({ type: "none" });
    expect(p.key("ArrowDown")).toEqual({ type: "none" });
    p.type("Oldest");
    expect(calls[1].signal?.aborted).toBe(true);
    await p.wait();
    held[1]();
    await vi.advanceTimersByTimeAsync(0);
    held[0]();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().patients.map((x) => x.id)).toEqual(["p1"]);
    expect(isFresh(p.state(), "Oldest")).toBe(true);
  });

  it("Tab leaves the list, except when there is a Try again to reach", async () => {
    const p = await open();
    expect(p.key("Tab")).toEqual({ type: "leave" });
    fail = 500;
    p.type("x");
    await p.wait();
    expect(p.key("Tab")).toEqual({ type: "none" });
  });
});

const view = (state: SearchState, text = "", canView: boolean | undefined = true) =>
  renderToStaticMarkup(
    <PatientResults state={state} text={text} canView={canView} markedId={null} caseId={caseId} onPick={() => {}} onRetry={() => {}} />
  );

describe("what the user sees", () => {
  it("rows with name, phone and Patient ID, and how many there are", async () => {
    const html = view((await open()).state());
    expect(html).toContain(`Patient ${tag(103)}`);
    expect(html).toContain("+91 98765 00103 · ASC-000103");
    expect(html).toContain("Showing 20 of 103. Type to find others.");
  });

  it("no last name or phone leaves no gap", async () => {
    const p = await open();
    p.type("Mononym");
    await p.wait();
    const html = view(p.state(), "Mononym");
    expect(html).toContain(">Mononym</span>");
    expect(html).toContain(">ASC-000004</span>");
    expect(html).not.toContain("null");
  });

  it("searching, with old rows dimmed", async () => {
    const p = await open();
    p.type("Asha");
    const html = view(p.state(), "Asha");
    expect(html).toContain("Searching…");
    expect(html).toContain("opacity-50");
    expect(html).toContain('aria-disabled="true"');
  });

  it("no match, with the phone hint for 3 to 6 digits", async () => {
    const p = await open();
    p.type("nobody");
    await p.wait();
    expect(view(p.state(), "nobody")).toContain("No patient found.</p>");
    p.type("98765");
    await p.wait();
    expect(view(p.state(), "98765")).toContain("No patient found. For a phone number, type at least 7 digits.");
  });

  it("a clinic without patients", async () => {
    patients = [];
    expect(view((await open()).state())).toContain("No patients yet.");
  });

  it("a failure shows no raw error, and Try again asks again", async () => {
    fail = 500;
    const p = await open();
    const html = view(p.state());
    expect(html).toContain("Could not load patients.");
    expect(html).toContain("Try again");
    expect(html).not.toContain("boom");
    fail = null;
    p.searcher.retry();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().patients).toHaveLength(20);
  });

  it("no right to view patients", async () => {
    const message = "You do not have access to patients. Ask your admin.";
    expect(view(INITIAL_SEARCH, "", false)).toContain(message);
    fail = 403;
    expect(view((await open()).state())).toContain(message);
  });

  const field = (chosen: FakePatient | null, locked = false) =>
    renderToStaticMarkup(
      <PatientPicker chosen={chosen} onChange={() => {}} onAddNew={() => {}} canView caseId={caseId} locked={locked} />
    );

  it("the closed field: placeholder, or name and Patient ID, named with the label", () => {
    expect(field(null)).toContain("Select patient…");
    expect(field(null)).toContain('aria-labelledby="rx-patient-label rx-patient-value"');
    expect(field(PATIENTS[0])).toContain("Oldest Zaveri");
    expect(field(PATIENTS[0])).toContain("ASC-000001");
    expect(calls).toHaveLength(0);
  });

  it("the patient the CRM opened stays locked", () => {
    expect(field(null, true)).toContain("Loading patient...");
    const html = field(PATIENTS[0], true);
    expect(html).toContain("Oldest Zaveri");
    expect(html).toContain("From CRM");
    expect(html).not.toContain("<button");
  });
});

describe("earlier prescriptions", () => {
  const slow = () => {
    const waiting: Record<string, ((rows: string[]) => void)[]> = {};
    const shown: string[][] = [];
    const loader = createHistoryLoader<string>(
      (id) => new Promise((resolve) => (waiting[id] ??= []).push(resolve)),
      (rows) => shown.push(rows)
    );
    return { loader, waiting, shown };
  };

  it("a late answer for the earlier patient is thrown away", async () => {
    const { loader, waiting, shown } = slow();
    const a = loader.select("a");
    const b = loader.select("b");
    waiting.b[0](["of b"]);
    waiting.a[0](["of a"]);
    await Promise.all([a, b]);
    expect(shown).toEqual([["of b"]]);
  });

  it("the reload after saving does nothing once another patient is chosen", async () => {
    const { loader, waiting, shown } = slow();
    loader.select("a");
    const b = loader.select("b");
    await loader.reload("a");
    expect(waiting.a).toHaveLength(1);
    waiting.b[0](["of b"]);
    await b;
    expect(shown).toEqual([["of b"]]);
  });
});
