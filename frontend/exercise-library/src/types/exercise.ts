export interface Exercise {
  id: string;
  name: string;
  bodyPart: string;
  condition: string;
  instructions: string;
  sets: number;
  reps: number;
  hold: number;
  frequency: string;
  isFree: boolean;
  videoUrl?: string;
  imageUrl?: string;
  /** Library pictures by gender (EL-7). */
  images?: GenderImages;
  /** The clinic's own photos of this exercise (front, side). */
  photos?: ExercisePhoto[];
  /** Part of the AV library (no clinic). Clinics cannot change it (EL-D-008). */
  isGlobal?: boolean;
  /** Ids of the categories the exercise carries (EL-D-005). */
  categoryIds?: string[];
  /** How it goes on a prescription (EL-D-013). BLOCKED = done by the therapist, in the "In clinic" part (EL-D-020). */
  rxMode?: RxMode;
  /** The therapist must pick the affected side (EL-D-014, Self-Epley). */
  requiresSide?: boolean;
}

/** HIDDEN (EL-D-017): never listed; can still arrive from an old Rx or template. */
export type RxMode = "PATIENT" | "CAREGIVER" | "BLOCKED" | "HIDDEN";
export type Side = "left" | "right";

export type PhotoAngle = "front" | "side";

export type PatientGender = "male" | "female" | "other";

export interface GenderImages {
  male?: string;
  female?: string;
}

export interface ExercisePhoto {
  angle: PhotoAngle;
  /** Changes on every upload; used to refresh a cached copy. */
  updatedAt: string;
}

export interface PrescriptionItem {
  exercise: Exercise;
  sets: number;
  reps: number;
  hold: number;
  frequency: string;
  note?: string;
  side?: Side;
}

export interface Patient {
  id: string;
  first_name: string;
  last_name: string;
  phone?: string | null;
  date_of_birth?: string | null;
  gender?: PatientGender | null;
  /** Per-clinic number behind the Patient ID. */
  display_number?: number | null;
}

/** A prescription as GET /prescriptions returns it. */
export interface SavedPrescription {
  id: string;
  patient_id: string;
  /** Who made it. */
  physio_id?: string;
  physio_notes?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  items: Array<{
    exercise_id: string;
    sets: number;
    reps: number;
    hold: number;
    frequency: string;
    note?: string | null;
    side?: Side | null;
    exercise?: Record<string, unknown> | null;
  }>;
}
