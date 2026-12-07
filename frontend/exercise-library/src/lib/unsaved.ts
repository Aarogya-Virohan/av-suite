/**
 * Whether the prescription on screen has changes that were not saved.
 * PrescriptionBuilder sets it; the header reads it before signing out.
 */
let unsaved = false;

export function setUnsavedPrescription(value: boolean): void {
  unsaved = value;
}

export function hasUnsavedPrescription(): boolean {
  return unsaved;
}

export const SIGN_OUT_UNSAVED_PROMPT = "Sign out? The prescription on screen has not been saved and will be lost.";
