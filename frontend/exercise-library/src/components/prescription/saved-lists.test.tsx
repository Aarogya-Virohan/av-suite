import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { updateTemplate, type ExerciseTemplate } from "@/lib/api";
import type { PrescriptionItem } from "@/types/exercise";
import { findSameName, listError, listItems, listPayload, replaceList, saveList, searchLists } from "./saved-lists";
import { SavedListsPanel, SavedListsView } from "./SavedListsPanel";
import { SaveListForm } from "./SaveListDialog";

const row = (id: string, position: number, exercise: Record<string, unknown> | null = {}, over = {}) => ({
  id: `row-${id}`, exercise_id: id, position, sets: 2, reps: 12, hold: 5, frequency: "Twice daily",
  note: null, exercise: exercise && { id, title: `Exercise ${id}`, rx_mode: "PATIENT", ...exercise }, ...over,
});
const list = (id: string, name: string, over: Partial<ExerciseTemplate> = {}): ExerciseTemplate => ({
  id, clinic_id: "c", name, description: null, is_global: false,
  created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", items: [row("a", 0)], ...over,
});
const item = (id: string, over: Partial<PrescriptionItem> = {}, rxMode: "PATIENT" | "BLOCKED" = "PATIENT") =>
  ({
    exercise: { id, name: id, rxMode, requiresSide: true }, sets: 3, reps: 8, hold: 4, frequency: "Daily", ...over,
  }) as PrescriptionItem;

/** A stubbed API: the calls made, and the answer for each. */
function api(answer: (method: string, path: string) => [number, unknown]) {
  const calls: { method: string; path: string; body?: Record<string, unknown> }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const path = url.split("/api/v1")[1];
    calls.push({ method, path, body: init.body ? JSON.parse(init.body as string) : undefined });
    const [status, data] = answer(method, path);
    return new Response(JSON.stringify(status < 400 ? { data } : { detail: data }), { status });
  });
  return calls;
}
const payload = listPayload("Knee  Week 1 ", "", [item("a")]);

afterEach(() => vi.unstubAllGlobals());

describe("using a saved list", () => {
  it("keeps order, dose and note, sets no side, and counts what is left out", () => {
    const { items, leftOut } = listItems(
      list("1", "x", {
        items: [
          row("c", 3, {}, { note: "Slow" }),
          row("a", 0, { requires_side: true }),
          row("gone", 1, null),
          row("hidden", 2, { rx_mode: "HIDDEN" }),
        ],
      })
    );
    expect(items.map((i) => i.exercise.id)).toEqual(["a", "c"]);
    expect(items[1]).toMatchObject({ sets: 2, reps: 12, hold: 5, frequency: "Twice daily", note: "Slow" });
    expect(items.every((i) => i.side === undefined)).toBe(true);
    expect(leftOut).toBe(2);
  });
});

describe("list names", () => {
  const lists = [
    list("old", "Knee week 1", { updated_at: "2026-12-02T00:00:00Z" }),
    list("new", " knee   WEEK 1", { updated_at: "2026-12-05T00:00:00Z" }),
    list("av", "Knee week 1", { is_global: true, updated_at: "2026-12-09T00:00:00Z" }),
    list("av-only", "Shoulder", { is_global: true }),
  ];

  it("compares without spaces and case, ignores AV lists, takes the one changed last", () => {
    expect(findSameName(lists, "  KNEE week   1 ")?.id).toBe("new");
    expect(findSameName(lists, "Knee week 2")).toBeUndefined();
    expect(findSameName(lists, "Shoulder")).toBeUndefined();
  });

  it("searches every word of the name", () => {
    expect(searchLists(lists, "week KNEE").map((l) => l.id)).toEqual(["old", "new", "av"]);
    expect(searchLists(lists, "")).toHaveLength(4);
  });
});

describe("what is saved", () => {
  it("has the dose and note, and no patient, side or guidance", () => {
    const saved = listPayload(" Knee ", "  ", [
      item("a", { side: "left", note: "  " }),
      item("b", { note: " Slow " }, "BLOCKED"),
    ]);
    expect(JSON.parse(JSON.stringify(saved))).toEqual({
      name: "Knee",
      items: [
        { exercise_id: "a", sets: 3, reps: 8, hold: 4, frequency: "Daily" },
        { exercise_id: "b", sets: 1, reps: 10, hold: 0, frequency: "Daily", note: "Slow" },
      ],
    });
  });
});

describe("saving", () => {
  const old = list("1", "Knee week 1", { description: "After surgery" });

  it("a new name is posted", async () => {
    const calls = api((method) => [200, method === "GET" ? [old] : { name: "Hip" }]);
    expect(await saveList(listPayload("Hip", "", [item("a")]))).toEqual({ saved: "Hip" });
    expect(calls.map((c) => c.method)).toEqual(["GET", "POST"]);
  });

  it("an existing name writes nothing", async () => {
    const calls = api(() => [200, [old]]);
    expect(await saveList(payload)).toEqual({ exists: old });
    expect(calls.map((c) => c.method)).toEqual(["GET"]);
  });

  it("replace puts on that list and keeps the old description", async () => {
    const calls = api(() => [200, { name: "Knee  Week 1" }]);
    await replaceList(old, payload);
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ method: "PUT", path: "/exercise-templates/1" });
    expect(calls[0].body?.description).toBe("After surgery");
    await replaceList(old, listPayload("Knee week 1", "New text", [item("a")]));
    expect(calls[1].body?.description).toBe("New text");
  });

  it("replace of a list that is gone creates it again", async () => {
    const calls = api((method) => (method === "PUT" ? [404, "Template not found"] : [201, { name: "Knee" }]));
    expect(await replaceList(old, payload)).toBe("Knee");
    expect(calls.map((c) => c.method)).toEqual(["PUT", "POST"]);
    expect(calls[1].body?.description).toBe("After surgery");
  });

  it("another error on replace is not turned into a new list", async () => {
    const calls = api(() => [500, "Something broke"]);
    await expect(replaceList(old, payload)).rejects.toThrow("Something broke");
    expect(calls).toHaveLength(1);
  });

  it("a failed name check still saves", async () => {
    const calls = api((method) => (method === "GET" ? [500, "x"] : [201, { name: "Knee" }]));
    expect(await saveList(payload)).toEqual({ saved: "Knee" });
    expect(calls.map((c) => c.method)).toEqual(["GET", "POST"]);
  });

  it("update calls PUT on the list", async () => {
    const calls = api(() => [200, old]);
    await updateTemplate("abc", payload);
    expect(calls[0]).toMatchObject({ method: "PUT", path: "/exercise-templates/abc" });
  });

  it("never shows the API's word for a list", () => {
    expect(listError(new Error("Template not found"), "Could not save.")).toBe("Could not save.");
    expect(listError(new Error("Please try again."), "Could not save.")).toBe("Please try again.");
  });
});

const noop = () => {};
const view = (props: Partial<React.ComponentProps<typeof SavedListsView>>) =>
  renderToStaticMarkup(
    <SavedListsView
      lists={null} loadError={null} actionError={null} search="" busyId={null}
      onSearch={noop} onRetry={noop} onUse={noop} onDelete={noop} {...props}
    />
  );

describe("the saved lists dialog", () => {
  it("has its button before anything is loaded", () => {
    expect(renderToStaticMarkup(<SavedListsPanel onUse={() => true} />)).toContain("Saved lists");
  });

  it("shows loading, the error with a way to retry, and the empty text", () => {
    expect(view({})).toContain("Loading...");
    const failed = view({ lists: [], loadError: "Could not reach the server." });
    expect(failed).toContain("Could not reach the server.");
    expect(failed).toContain("Try again");
    expect(failed).not.toContain("No saved lists yet");
    expect(view({ lists: [] })).toContain(
      "No saved lists yet. Add exercises, set the dose, then choose Save as list."
    );
  });

  it("an own list can be deleted, an AV list cannot", () => {
    const own = view({ lists: [list("1", "Knee week 1", { description: "After surgery" })] });
    expect(own).toContain("After surgery");
    expect(own).toContain("1 exercise");
    expect(own).toContain("Exercise a");
    expect(own).toContain('aria-label="Delete list Knee week 1"');
    const av = view({ lists: [list("2", "Shoulder", { is_global: true })] });
    expect(av).toContain(">AV<");
    expect(av).not.toContain("Delete list");
  });

  it("searches only when there are more than 8 lists", () => {
    const many = Array.from({ length: 9 }, (_, i) => list(String(i), `List ${i}`));
    expect(view({ lists: many.slice(0, 8) })).not.toContain("Search by name");
    expect(view({ lists: many })).toContain("Search by name");
    expect(view({ lists: many, search: "zzz" })).toContain("No list matches your search.");
  });
});

const form = (items: PrescriptionItem[], exists = false) =>
  renderToStaticMarkup(
    <SaveListForm
      name="Knee" description="" items={items} exists={exists} busy={false} error={null}
      onName={noop} onDescription={noop} onSave={noop} onReplace={noop} onRename={noop} onCancel={noop}
    />
  );

describe("the save dialog", () => {
  it("speaks of notes only when there is one", () => {
    const notes = "Please remove anything that is about one patient only.";
    expect(form([item("a")])).toContain("Saves the 1 exercise on screen");
    expect(form([item("a", { note: " " })])).not.toContain(notes);
    expect(form([item("a", { note: "Slow" })])).toContain(notes);
  });

  it("asks before it replaces", () => {
    const html = form([item("a")], true);
    expect(html).toContain("A list with this name already exists. Replace it for everyone in your clinic?");
    expect(html).toContain("Choose another name");
    expect(html).not.toContain("Save list");
  });

  it("stops at 50 exercises", () => {
    const many = Array.from({ length: 51 }, (_, i) => item(String(i)));
    expect(form(many)).toContain("A list can have up to 50 exercises.");
    expect(form(many.slice(1))).not.toContain("up to 50");
  });
});
