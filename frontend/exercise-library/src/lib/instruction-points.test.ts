import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { instructionPoints } from "./instruction-points";

// The same list as CASES in backend/tests/test_instruction_points.py.
const CASES: [string, string, string[]][] = [
  ["full stop", "Lie on your back. Lift the leg.", ["Lie on your back.", "Lift the leg."]],
  ["exclamation and question mark", "Keep going! Does it hurt? Stop at once.", ["Keep going!", "Does it hurt?", "Stop at once."]],
  ["Hindi", "पीठ के बल लेटें। पैर धीरे उठाएँ।", ["पीठ के बल लेटें।", "पैर धीरे उठाएँ।"]],
  ["Tamil", "நேராகப் படுக்கவும். காலை மெதுவாக உயர்த்தவும்.", ["நேராகப் படுக்கவும்.", "காலை மெதுவாக உயர்த்தவும்."]],
  ["Urdu", "کمر کے بل لیٹیں۔ کیا درد ہے؟ ٹانگ آہستہ اٹھائیں۔", ["کمر کے بل لیٹیں۔", "کیا درد ہے؟", "ٹانگ آہستہ اٹھائیں۔"]],
  ["no white space after the mark", "Lie down.Lift the leg.", ["Lie down.Lift the leg."]],
  ["line break", "Lie on your back\nLift the leg", ["Lie on your back", "Lift the leg"]],
  ["Windows line break and an empty line", "Lie on your back.\r\n\r\nLift the leg.", ["Lie on your back.", "Lift the leg."]],
  ["line break before a small letter", "Lie on your back with\nknees bent. Lift the leg.", ["Lie on your back with\nknees bent.", "Lift the leg."]],
  ["e.g.", "Hold a support, e.g. A chair. Stand tall.", ["Hold a support, e.g. A chair.", "Stand tall."]],
  ["i.e. in a bracket", "Use the good side (i.e. The left). Stand tall.", ["Use the good side (i.e. The left).", "Stand tall."]],
  ["approx.", "Bend approx. 30 degrees. Stand tall.", ["Bend approx. 30 degrees.", "Stand tall."]],
  ["vs.", "Feel left vs. Right side. Stand tall.", ["Feel left vs. Right side.", "Stand tall."]],
  ["etc.", "Use a towel, belt etc. Pull it gently.", ["Use a towel, belt etc. Pull it gently."]],
  ["no.", "Use band No. 3 today. Stand tall.", ["Use band No. 3 today.", "Stand tall."]],
  ["a word that only ends like a short form", "Sit at the piano. Stand up tall.", ["Sit at the piano.", "Stand up tall."]],
  ["number with a dot", "Repeat it 10. Rest for a minute. Stand tall.", ["Repeat it 10. Rest for a minute.", "Stand tall."]],
  ["a name that ends in a number", "Press on L5. Breathe out slowly.", ["Press on L5.", "Breathe out slowly."]],
  ["small letter after the dot", "Lift the leg. then lower it. Stand tall.", ["Lift the leg. then lower it.", "Stand tall."]],
  ["2.5", "Hold a 2.5 kg weight. Lift it 2.5 cm.", ["Hold a 2.5 kg weight.", "Lift it 2.5 cm."]],
  ["one word joins the one before", "Lift the leg. Hold. Relax. Lower it slowly.", ["Lift the leg. Hold. Relax.", "Lower it slowly."]],
  ["one word first", "Relax. Lift the leg.", ["Relax.", "Lift the leg."]],
  ["one word last", "Lift the leg. Hold.", ["Lift the leg. Hold."]],
  ["one point", "Lift the leg slowly.", ["Lift the leg slowly."]],
  ["no mark at all", "Lift the leg slowly", ["Lift the leg slowly"]],
  ["own list with -", "Do this:\n- Lie down. Rest well.\n- Lift the leg.", ["Do this:\n- Lie down. Rest well.\n- Lift the leg."]],
  ["own list with •", "• Lie down now.\n• Lift the leg.", ["• Lie down now.\n• Lift the leg."]],
  ["own list with *", "* Lie down now.\n  * Lift the leg.", ["* Lie down now.\n  * Lift the leg."]],
  ["own list with 1.", "1. Lie down now.\n2. Lift the leg.", ["1. Lie down now.\n2. Lift the leg."]],
  ["own list with 1)", "Do this:\n1) Lie down now.\n2) Lift the leg.", ["Do this:\n1) Lie down now.\n2) Lift the leg."]],
  ["a line that starts with 2.5 is no list", "2.5 kg in each hand. Lift both arms.", ["2.5 kg in each hand.", "Lift both arms."]],
  ["white space around and between", "  Lie on your back.   Lift the leg. ", ["Lie on your back.", "Lift the leg."]],
  ["HTML characters", "Bend <90 degrees & hold it. Keep \"tall\" > slouched.", ["Bend <90 degrees & hold it.", "Keep \"tall\" > slouched."]],
  ["empty", "", []],
  ["white space only", " \n ", []],
];

const words = (text: string) => text.split(/\s+/).filter(Boolean);

describe("the bullet rule for exercise instructions", () => {
  it.each(CASES)("%s", (_name, text, points) => {
    expect(instructionPoints(text)).toEqual(points);
    expect(words(points.join(" "))).toEqual(words(text)); // no word lost, added or moved
  });

  it("takes a missing text", () => {
    expect(instructionPoints(null)).toEqual([]);
    expect(instructionPoints(undefined)).toEqual([]);
  });

  it("has no regex lookbehind, which older Safari cannot read", () => {
    const source = readFileSync(path.join(__dirname, "instruction-points.ts"), "utf8");
    expect(source).not.toMatch(/\(\?<[=!]/);
  });
});
