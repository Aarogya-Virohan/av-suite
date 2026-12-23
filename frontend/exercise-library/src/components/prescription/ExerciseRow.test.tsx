import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ExerciseRow } from "./ExerciseRow";
import type { Exercise, RxMode } from "@/types/exercise";

const row = (rxMode: RxMode, ex: Partial<Exercise> = {}) =>
  renderToStaticMarkup(
    <ExerciseRow
      index={1}
      item={{
        exercise: {
          id: "e", name: "Thoracic mobilisation", bodyPart: "Thoracic", condition: "", instructions: "", sets: 3,
          reps: 10, hold: 0, frequency: "Daily", isFree: true, rxMode, ...ex,
        },
        sets: 3, reps: 10, hold: 0, frequency: "Daily",
      }}
      onChange={() => {}}
      onRemove={() => {}}
      noteSuggestions={["Stop if pain increases"]}
    />
  );

describe("a row of the prescription", () => {
  it("in clinic: name, body part, note and remove, but no dose and no quick picks", () => {
    const html = row("BLOCKED");
    for (const shown of ["Thoracic mobilisation", "Note (prints on the patient&#x27;s PDF)", "Remove Thoracic mobilisation"])
      expect(html).toContain(shown);
    for (const hidden of ["Sets", "Reps", "Hold", "Frequency", "Stop if pain increases", "Affected side"])
      expect(html).not.toContain(hidden);
  });

  it("in clinic: asks the side when the exercise needs one", () => {
    expect(row("BLOCKED", { requiresSide: true })).toContain("Affected side");
  });

  it("at home: keeps the dose and the quick picks", () => {
    const html = row("PATIENT");
    for (const shown of ["Sets", "Reps", "Hold", "Frequency", "Stop if pain increases"]) expect(html).toContain(shown);
  });
});
