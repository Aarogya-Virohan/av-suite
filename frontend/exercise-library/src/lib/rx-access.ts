import type { SavedPrescription } from "@/types/exercise";
import { can, type Me } from "@/lib/api";

/**
 * Why the signed-in user cannot change a saved prescription (LIVE-C3), or null
 * when he can. The server keeps the rule (prescriptions.edit: "own" = only what
 * you made yourself); this only says it before the editing. While the user is
 * not known, nothing is refused here and the server decides.
 */
export type ChangeRefusal = "colleague" | "no-edit";

export function changeRefusal(
  me: Me | null | undefined,
  rx: Pick<SavedPrescription, "physio_id"> | undefined
): ChangeRefusal | null {
  if (!me?.capabilities || !rx) return null;
  if (!can(me, "prescriptions.edit")) return "no-edit";
  if (me.capabilities["prescriptions.edit"] === "all" || !me.user.id || !rx.physio_id) return null;
  return rx.physio_id === me.user.id ? null : "colleague";
}

export function refusalText(refusal: ChangeRefusal, canCreate: boolean): string {
  const why =
    refusal === "colleague"
      ? "A colleague made this prescription, so only they can change it."
      : "Your access does not include changing a saved prescription.";
  return canCreate ? `${why} You can save your version as a new prescription.` : why;
}
