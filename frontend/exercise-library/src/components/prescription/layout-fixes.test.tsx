import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Exercise, Patient } from "@/types/exercise";
import { KnownPhoneHint } from "./AddPatientForm";
import { DosageFields } from "./DosageFields";
import { ListContent } from "./SavedListsPanel";

describe("sets, reps and hold (EL-03, EL-06)", () => {
  const html = renderToStaticMarkup(
    <DosageFields
      item={{ exercise: {} as Exercise, sets: 1, reps: 10, hold: 0, frequency: "Old wording" }}
      onChange={() => {}}
      noteSuggestions={[]}
    />
  );
  it("the number stands between the two buttons, and no label can press one", () => {
    for (const name of ["Sets", "Reps", "Hold"]) {
      const order = [`aria-label="Decrease ${name}"`, `aria-label="${name}"`, `aria-label="Increase ${name}"`].map((x) => html.indexOf(x));
      expect(order.every((x) => x >= 0)).toBe(true);
      expect([...order].sort((a, b) => a - b)).toEqual(order);
    }
    // Only Frequency (a select) is wrapped in a label.
    expect(html.match(/<label/g)).toHaveLength(1);
  });
  it("an old frequency outside the list is kept", () => expect(html).toContain("Old wording"));
  it("the note hint is short", () => expect(html).toContain('placeholder="Note, e.g. stop if pain increases"'));
});

describe("saved lists (EL-04)", () => {
  const view = (n: number, description: string | null = null) =>
    renderToStaticMarkup(
      <ListContent name="Back" description={description} exercises={Array.from({ length: n }, (_, i) => `Exercise ${i + 1}`)} />
    );
  it("a short list is shown whole", () => {
    expect(view(4)).toContain("Exercise 1, Exercise 2, Exercise 3, Exercise 4");
    expect(view(4)).not.toContain("Show all");
    expect(view(4)).not.toContain("truncate");
  });
  it("a long list or description can be opened", () => {
    expect(view(6)).toContain("Exercise 4 and 2 more");
    expect(view(6)).toContain("Show all");
    expect(view(1, "x".repeat(200))).toContain("Show all");
  });
  it("an empty list does not break", () => expect(view(0)).not.toContain("more"));
});

describe("the hint for a known phone (LIVE-B6)", () => {
  const patients = Array.from({ length: 7 }, (_, i): Patient => ({ id: `${i}`, first_name: `Name${i}`, last_name: "Rao", display_number: i }));
  const html = renderToStaticMarkup(
    <KnownPhoneHint phone="9811122233" patients={patients} caseId={(n) => `ASC-${n}`} onUse={() => {}} />
  );
  it("names the patients and lets the person go on", () => {
    expect(html).toContain("+91 98111 22233 is already saved for:");
    expect(html).toContain("Name0 Rao");
    expect(html).toContain("ASC-4");
    expect(html).toContain("and 2 more");
    expect(html).toContain("You can still add the new patient");
  });
});
