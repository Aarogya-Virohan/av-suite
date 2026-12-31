import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SearchBar } from "@/components/library/SearchBar";
import { ExerciseCard } from "@/components/library/ExerciseCard";
import type { Exercise } from "@/types/exercise";
import { QuickPicks } from "./QuickPicks";

// Measured in a browser at 360 px with 130% text; here only that the rules stay in place.
describe("large text on a phone", () => {
  it("the buttons of a card may go on a second line and are never wider than the card", () => {
    const html = renderToStaticMarkup(
      <ExerciseCard exercise={{ id: "1", name: "Bridge", instructions: "" } as Exercise} isAdded onAdd={() => {}} onEditPhotos={() => {}} />
    );
    expect(html).toMatch(/class="flex max-w-full shrink-0 flex-wrap[^"]*"><button[^>]*aria-label="Clinic photos/);
  });

  it("the search hint has the whole box until there is a button in it", () => {
    const box = (value: string, busy = false) => renderToStaticMarkup(<SearchBar value={value} busy={busy} onChange={() => {}} />);
    expect(box("")).toMatch(/\bpr-3\b/);
    expect(box("knee")).toMatch(/\bpr-10\b/);
    expect(box("", true)).toMatch(/\bpr-10\b/);
  });

  it("a quick note is shown word for word and may take more lines when the row is narrow", () => {
    const phrase = "Stop if pain goes above 5/10";
    const html = renderToStaticMarkup(<QuickPicks label="Quick guidance" options={[phrase]} current="" onPick={() => {}} />);
    expect(html).toContain(`>${phrase}</span>`);
    expect(html).toContain("@max-[15rem]:whitespace-normal");
  });
});
