import type { Patient } from "@/types/exercise";
import type { PatientPage } from "@/lib/patient-search";

/** How long "Add patient" waits for the answer before it saves without the hint. */
const WAIT_MS = 4000;

/** Patients with exactly this 10-digit number (the search also finds longer numbers that contain it). */
export function withPhone(patients: Patient[], phone: string): Patient[] {
  return patients.filter((p) => {
    const digits = (p.phone ?? "").replace(/\D/g, "");
    return digits === phone || digits === `91${phone}` || digits === `0${phone}`;
  });
}

/**
 * Who already has this number (LIVE-B6). Only a hint: no access to patients, a
 * failed or a slow search gives an empty list, and the patient can be added.
 */
export async function patientsWithPhone(
  search: (text: string, signal?: AbortSignal) => Promise<PatientPage>,
  phone: string
): Promise<Patient[]> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const tooSlow = new Promise<Patient[]>((resolve) => {
    timer = setTimeout(() => {
      controller.abort();
      resolve([]);
    }, WAIT_MS);
  });
  try {
    return await Promise.race([search(phone, controller.signal).then((page) => withPhone(page.patients, phone)), tooSlow]);
  } catch {
    return [];
  } finally {
    clearTimeout(timer);
  }
}
