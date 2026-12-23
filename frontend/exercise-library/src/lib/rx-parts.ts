/**
 * The two parts of a prescription (EL-D-020). Exercises the therapist does
 * (rx_mode BLOCKED) go in "In clinic", every other one in "At home". The part
 * follows from the exercise; nothing extra is stored, and the order of the
 * items is never changed by showing them in two parts.
 */
import type { PrescriptionItem } from "@/types/exercise";

// Same text the builder has sent with every new prescription since the
// start; now only the starting value of an editable field.
export const DEFAULT_PHYSIO_NOTES =
  "Please follow sets and reps instructions carefully. Reach out if you feel acute discomfort.";

/** The API needs dose values; an in-clinic row has none, so the API's own defaults go. */
const CLINIC_DOSE = { sets: 1, reps: 10, hold: 0, frequency: "Daily" };

export function isInClinic(item: PrescriptionItem): boolean {
  return item.exercise.rxMode === "BLOCKED";
}

export function splitParts(items: PrescriptionItem[]): { home: PrescriptionItem[]; clinic: PrescriptionItem[] } {
  return { home: items.filter((i) => !isInClinic(i)), clinic: items.filter(isInClinic) };
}

/** There are exercises, and none of them is for home. */
export function isClinicOnly(items: PrescriptionItem[]): boolean {
  return items.length > 0 && items.every(isInClinic);
}

export function doseOf(item: PrescriptionItem) {
  return isInClinic(item)
    ? CLINIC_DOSE
    : { sets: item.sets, reps: item.reps, hold: item.hold, frequency: item.frequency };
}

/**
 * The guidance to show and send. The starting text speaks of sets and reps, so
 * it is left out when nothing is for home; text the doctor typed always stays.
 */
export function guidanceFor(items: PrescriptionItem[], guidance: string, typed: boolean): string {
  return !typed && isClinicOnly(items) && guidance.trim() === DEFAULT_PHYSIO_NOTES ? "" : guidance;
}

/** Equal keys = nothing changed since the last save. */
export function itemsKey(items: PrescriptionItem[], guidance: string): string {
  return JSON.stringify([
    items.map((i) => {
      const d = doseOf(i);
      return [i.exercise.id, d.sets, d.reps, d.hold, d.frequency, (i.note || "").trim(), i.side ?? ""];
    }),
    guidance.trim(),
  ]);
}

export function toPayload(items: PrescriptionItem[]) {
  return items.map((i) => ({
    exercise_id: i.exercise.id,
    ...doseOf(i),
    note: i.note?.trim() || undefined,
    side: i.exercise.requiresSide ? i.side : undefined,
  }));
}
