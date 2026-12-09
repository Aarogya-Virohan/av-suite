import type { PostureReport } from "@/types/posture"

/**
 * The body for POST /posture/report/pdf: the report id, plus the annotated
 * photographs this screen holds for a report that was just made. A report
 * opened from the saved list has no photographs, so none are sent for it.
 * Nothing else from the screen goes with it.
 */
export function pdfRequestBody(report: PostureReport): {
  reportId: string | undefined
  photos?: Partial<Record<"front" | "side" | "back", string>>
} {
  const photos: Partial<Record<"front" | "side" | "back", string>> = {}
  for (const view of ["front", "side", "back"] as const) {
    const photo = report.views?.[view]?.photoUrl
    if (typeof photo === "string" && photo !== "") photos[view] = photo
  }
  return Object.keys(photos).length > 0
    ? { reportId: report.reportId, photos }
    : { reportId: report.reportId }
}
