/**
 * Earlier prescriptions of the chosen patient. An answer that arrives after the
 * user moved to another patient, or after a newer request, is thrown away.
 */
export function createHistoryLoader<T>(load: (patientId: string) => Promise<T[]>, show: (rows: T[]) => void) {
  let current = "";
  let latest = 0;
  const run = async () => {
    const mine = ++latest;
    if (!current) return;
    let rows: T[];
    try {
      rows = await load(current);
    } catch {
      rows = [];
    }
    if (mine === latest) show(rows);
  };
  return {
    /** A patient was chosen ('' for none). */
    select(patientId: string) {
      current = patientId;
      return run();
    },
    /** Load again after saving; ignored if another patient is chosen by now. */
    async reload(patientId: string) {
      if (patientId === current) await run();
    },
  };
}
