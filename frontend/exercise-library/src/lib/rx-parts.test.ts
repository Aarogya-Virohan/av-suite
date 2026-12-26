import { describe, expect, it } from "vitest";
import type { Exercise, PrescriptionItem, RxMode } from "@/types/exercise";
import { DEFAULT_PHYSIO_NOTES, guidanceFor, isClinicOnly, itemsKey, splitParts, toPayload } from "./rx-parts";

const item = (id: string, rxMode: RxMode = "PATIENT", extra: Partial<PrescriptionItem> = {}, ex: Partial<Exercise> = {}): PrescriptionItem => ({
  exercise: {
    id, name: id, bodyPart: "Hip", condition: "", instructions: "", sets: 3, reps: 12, hold: 5,
    frequency: "Twice daily", isFree: true, rxMode, ...ex,
  },
  sets: 3, reps: 12, hold: 5, frequency: "Twice daily", ...extra,
});
const ids = (items: PrescriptionItem[]) => items.map((i) => i.exercise.id);

describe("the two parts of a prescription", () => {
  const mixed = [item("c1", "BLOCKED"), item("h1"), item("c2", "BLOCKED"), item("h2", "CAREGIVER"), item("old", "HIDDEN")];

  it("puts only the therapist's exercises in the clinic part, each part in list order", () => {
    const { home, clinic } = splitParts(mixed);
    expect(ids(home)).toEqual(["h1", "h2", "old"]);
    expect(ids(clinic)).toEqual(["c1", "c2"]);
  });

  it("sends the items in the stored order", () => {
    expect(toPayload(mixed).map((p) => p.exercise_id)).toEqual(ids(mixed));
  });

  it("knows a clinic-only plan; an empty one is not", () => {
    expect(isClinicOnly([item("c", "BLOCKED")])).toBe(true);
    expect(isClinicOnly(mixed)).toBe(false);
    expect(isClinicOnly([])).toBe(false);
  });

  it("sends the API defaults as the dose of a clinic row, with its note and side", () => {
    const row = item("c", "BLOCKED", { sets: 99, note: " grade 2 ", side: "left" }, { requiresSide: true });
    expect(toPayload([row, item("h", "PATIENT", { side: "left" })])).toEqual([
      { exercise_id: "c", sets: 1, reps: 10, hold: 0, frequency: "Daily", note: "grade 2", side: "left" },
      { exercise_id: "h", sets: 3, reps: 12, hold: 5, frequency: "Twice daily", note: undefined, side: undefined },
    ]);
  });
});

describe("unsaved changes", () => {
  it("sees a changed note or side of a clinic row, not its hidden dose", () => {
    const base = itemsKey([item("c", "BLOCKED")], "");
    expect(itemsKey([item("c", "BLOCKED", { sets: 1, reps: 1 })], "")).toBe(base);
    expect(itemsKey([item("c", "BLOCKED", { note: "x" })], "")).not.toBe(base);
    expect(itemsKey([item("c", "BLOCKED", { side: "right" })], "")).not.toBe(base);
  });

  it("sees a changed dose of a home row", () => {
    expect(itemsKey([item("h", "PATIENT", { sets: 4 })], "")).not.toBe(itemsKey([item("h")], ""));
  });
});

describe("guidance", () => {
  const clinic = [item("c", "BLOCKED")];
  it("leaves the untouched starting text out only when nothing is for home", () => {
    expect(guidanceFor(clinic, DEFAULT_PHYSIO_NOTES, false)).toBe("");
    expect(guidanceFor([...clinic, item("h")], DEFAULT_PHYSIO_NOTES, false)).toBe(DEFAULT_PHYSIO_NOTES);
  });
  it("always keeps what the doctor typed", () => {
    expect(guidanceFor(clinic, "Rest today.", true)).toBe("Rest today.");
    expect(guidanceFor(clinic, DEFAULT_PHYSIO_NOTES, true)).toBe(DEFAULT_PHYSIO_NOTES);
  });
});
