/**
 * Saved lists: a clinic's own lists of exercises with their dose (EL-D-027).
 * The API calls them templates; that word never reaches the screen.
 */
import type { PrescriptionItem } from "@/types/exercise";
import {
  ApiError,
  createTemplate,
  fetchTemplates,
  mapBackendExerciseToFrontend,
  updateTemplate,
  type ExerciseTemplate,
  type TemplatePayload,
} from "@/lib/api";
import { doseOf } from "@/lib/rx-parts";

export const NAME_MAX = 200;
export const DESCRIPTION_MAX = 2000;
export const EXERCISES_MAX = 50;

export const exercisesText = (n: number) => `${n} ${n === 1 ? "exercise" : "exercises"}`;

/** A list as prescription rows, in the list's order. The side is never filled
 * in. Exercises that are gone or no longer offered are left out and counted. */
export function listItems(list: ExerciseTemplate): { items: PrescriptionItem[]; leftOut: number } {
  const items = [...list.items]
    .sort((a, b) => a.position - b.position)
    .flatMap((it) => {
      if (!it.exercise) return [];
      const exercise = mapBackendExerciseToFrontend(it.exercise);
      if (exercise.rxMode === "HIDDEN") return [];
      return [
        {
          exercise,
          sets: it.sets,
          reps: it.reps,
          hold: it.hold,
          frequency: it.frequency,
          note: it.note ?? undefined,
        },
      ];
    });
  return { items, leftOut: list.items.length - items.length };
}

const comparable = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();

/** The clinic's own list with this name; of several, the one changed last. */
export function findSameName(lists: ExerciseTemplate[], name: string): ExerciseTemplate | undefined {
  const wanted = comparable(name);
  return lists
    .filter((l) => !l.is_global && comparable(l.name) === wanted)
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))[0];
}

/** Lists whose name has every word of the search. */
export function searchLists(lists: ExerciseTemplate[], search: string): ExerciseTemplate[] {
  const words = comparable(search).split(" ");
  return lists.filter((l) => words.every((w) => comparable(l.name).includes(w)));
}

/** What a list keeps: exercises, dose and notes. No patient, side or guidance. */
export function listPayload(name: string, description: string, items: PrescriptionItem[]): TemplatePayload {
  return {
    name: name.trim(),
    description: description.trim() || undefined,
    items: items.map((i) => ({
      exercise_id: i.exercise.id,
      ...doseOf(i),
      note: i.note?.trim() || undefined,
    })),
  };
}

/** Save as a new list, unless the clinic already has one with this name; then
 * nothing is written and that list is returned. A failed check never blocks. */
export async function saveList(payload: TemplatePayload): Promise<{ saved: string } | { exists: ExerciseTemplate }> {
  const lists = await fetchTemplates().catch(() => []);
  const same = findSameName(lists, payload.name);
  if (same) return { exists: same };
  return { saved: (await createTemplate(payload)).name };
}

/** Replace a list. An empty description keeps the old one; a list deleted in
 * the meantime is created again. Returns the saved name. */
export async function replaceList(target: ExerciseTemplate, payload: TemplatePayload): Promise<string> {
  const next = { ...payload, description: payload.description ?? target.description ?? undefined };
  try {
    return (await updateTemplate(target.id, next)).name;
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return (await createTemplate(next)).name;
    throw err;
  }
}

/** The server's message, unless it uses the API's word for a list. */
export function listError(err: unknown, fallback: string): string {
  const message = err instanceof Error ? err.message : "";
  return message && !/template/i.test(message) ? message : fallback;
}
