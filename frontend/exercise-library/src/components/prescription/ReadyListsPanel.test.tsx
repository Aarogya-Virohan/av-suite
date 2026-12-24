import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConditionView, ReadyListsPanel, doseText, groupConditions, phaseItems } from "./ReadyListsPanel";
import { fetchConditionList, fetchConditionLists, type ConditionList, type ConditionListSummary } from "@/lib/api";
import { toPayload } from "@/lib/rx-parts";

const summary = (name: string, specialty: string): ConditionListSummary => ({
  key: name.toLowerCase(), name, specialty, phases: [],
});
const LISTS = [
  summary("Frozen shoulder", "Orthopaedic"),
  summary("Stroke, early", "Neurological"),
  summary("Shoulder replacement", "Orthopaedic"),
];

const item = (id: string, title: string, over = {}, exercise = {}) => ({
  id, exercise_id: id, position: 0, sets: 2, reps: 10, hold: 5, frequency: "Twice daily", note: null,
  exercise: { id, title, rx_mode: "PATIENT", requires_side: false, ...exercise }, ...over,
});
const CONDITION: ConditionList = {
  key: "example", name: "Example condition", specialty: "Orthopaedic", version: 1,
  summary: "About it", red_flags: "First flag\nSecond flag",
  sources: [{ title: "Guideline", organisation: "Society", year: 2020, url: "https://example.org/g" }],
  phases: [
    {
      order: 1, name: "Early", timing: "Weeks 0 to 6", goals: "Less pain", start_when: null, move_on_when: null,
      precautions: "Stay comfortable", left_out: 1,
      items: [
        item("a", "Pendulum", { note: "Slow" }),
        item("b", "Joint mobilisation", {}, { rx_mode: "BLOCKED" }),
        item("c", "Table slide", { hold: 0, sets: 1 }, { requires_side: true }),
      ],
    },
    {
      order: 2, name: "Later", timing: null, goals: "Strength", start_when: null, move_on_when: null,
      precautions: null, left_out: 0, items: [item("d", "Wall push-up")],
    },
  ],
};
const view = (index: number) =>
  renderToStaticMarkup(<ConditionView condition={CONDITION} phase={CONDITION.phases[index]} onPhase={() => {}} />);

afterEach(() => vi.unstubAllGlobals());

describe("ready lists", () => {
  it("shows nothing before there is a list", () => {
    expect(renderToStaticMarkup(<ReadyListsPanel onUse={() => true} />)).toBe("");
  });

  it("groups by specialty and searches the name, every word, any case", () => {
    expect(groupConditions(LISTS, "").map((g) => [g.specialty, g.conditions.length])).toEqual([
      ["Orthopaedic", 2],
      ["Neurological", 1],
    ]);
    const names = (s: string) => groupConditions(LISTS, s).flatMap((g) => g.conditions.map((c) => c.name));
    expect(names("  SHOULDER ")).toEqual(["Frozen shoulder", "Shoulder replacement"]);
    expect(names("shoulder froz")).toEqual(["Frozen shoulder"]);
    expect(names("knee")).toEqual([]);
  });

  it("shows red flags first, then the chosen phase with goals, precautions and dose", () => {
    const html = view(0);
    const order = ["First flag", "Weeks 0 to 6", "Less pain", "Stay comfortable", "Pendulum", "Guideline"].map((t) =>
      html.indexOf(t)
    );
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(order[0]).toBeGreaterThan(-1);
    expect(html).toContain("2 sets × 10 reps · hold 5 s · Twice daily");
    expect(html).toContain("1 exercise of this phase is no longer in the library.");
    expect(html).not.toContain("Wall push-up");
    expect(view(1)).toContain("Wall push-up");
  });

  it("an in-clinic exercise has no dose", () => {
    const only = { ...CONDITION.phases[0], items: [CONDITION.phases[0].items[1]] };
    const html = renderToStaticMarkup(<ConditionView condition={CONDITION} phase={only} onPhase={() => {}} />);
    expect(html).toContain("In clinic");
    expect(html).not.toContain("sets");
  });

  it("fills the prescription with dose and note, and leaves the side to the therapist", () => {
    const items = phaseItems(CONDITION.phases[0]);
    expect(items[2].exercise.requiresSide).toBe(true);
    expect(items.every((i) => i.side === undefined)).toBe(true);
    expect(doseText(items[2])).toBe("1 set × 10 reps · Twice daily");
    expect(toPayload(items)[0]).toEqual({
      exercise_id: "a", sets: 2, reps: 10, hold: 5, frequency: "Twice daily", note: "Slow", side: undefined,
    });
  });

  it("reads the two addresses of the API", async () => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      calls.push(url);
      return new Response(JSON.stringify({ data: url.endsWith("/condition-lists") ? null : CONDITION }));
    });
    expect(await fetchConditionLists()).toEqual([]);
    expect((await fetchConditionList("a b")).key).toBe("example");
    expect(calls.map((c) => c.split("/api/v1")[1])).toEqual(["/condition-lists", "/condition-lists/a%20b"]);
  });
});
