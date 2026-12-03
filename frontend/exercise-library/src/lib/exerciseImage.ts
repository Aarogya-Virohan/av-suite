import type { Exercise, PatientGender } from "@/types/exercise";

/**
 * Library pictures to try, best first (EL-7): the patient's gender, then the
 * other one, then the older picture link. With no patient, or gender "other"
 * or empty, male comes first. The Rx PDF uses the same order.
 */
export function pictureCandidates(
  exercise: Pick<Exercise, "images" | "imageUrl">,
  gender?: PatientGender | null
): string[] {
  const order = gender === "female" ? (["female", "male"] as const) : (["male", "female"] as const);
  return [...order.map((g) => exercise.images?.[g]), exercise.imageUrl].filter((url): url is string => !!url);
}
