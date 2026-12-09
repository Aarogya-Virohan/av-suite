"use client"

import { useEffect, useState } from "react"

import { listPatientReports, type SavedReportListing } from "@/lib/api"
import { formatReportDate } from "@/lib/formatDate"

// Posture reports already saved for this patient. Opening one shows the saved
// report again (without photographs) and its PDF can be downloaded again.
//
// The section is always on screen once a patient is chosen. It used to return
// nothing while loading, when the list was empty and when loading failed, so
// a clinician could not tell the feature from a missing one.

export type PreviousReportsState =
  | { status: "loading" }
  | { status: "failed" }
  | { status: "ready"; reports: SavedReportListing[] }

/** The reports of one patient, or "failed". Only the patient asked for is listed. */
export async function loadPreviousReports(
  patientId: string,
  list: (patientId: string) => Promise<SavedReportListing[]> = listPatientReports,
): Promise<PreviousReportsState> {
  try {
    return { status: "ready", reports: await list(patientId) }
  } catch {
    return { status: "failed" }
  }
}

export function PreviousReportsView({
  state,
  onOpen,
  onRetry,
  busyId,
}: {
  state: PreviousReportsState
  onOpen: (reportId: string) => void
  onRetry: () => void
  busyId: string | null
}) {
  return (
    <div className="no-print mt-4 rounded-2xl border border-[#E3DCCB] bg-[#FFFDF7] p-5 sm:p-6" data-testid="previous-reports">
      <h2 className="font-display text-[17px] font-bold text-[#141A33]">Earlier posture reports</h2>

      {state.status === "loading" && (
        <p className="mt-3 text-[14px] text-[#5D6380]" data-testid="previous-reports-loading">
          Loading earlier reports…
        </p>
      )}

      {state.status === "failed" && (
        <div className="mt-3 flex flex-wrap items-center gap-3" data-testid="previous-reports-failed">
          <p className="text-[14px] text-[#5D6380]">Could not load earlier reports.</p>
          <button
            type="button"
            onClick={onRetry}
            className="h-9 rounded-lg border border-[#E3DCCB] bg-[#FFFDF7] px-3 text-[13px] font-semibold text-[#141A33] transition hover:bg-[#F3EEE2]"
            data-testid="previous-reports-retry"
          >
            Try again
          </button>
        </div>
      )}

      {state.status === "ready" && state.reports.length === 0 && (
        <p className="mt-3 text-[14px] text-[#5D6380]" data-testid="previous-reports-empty">
          No earlier posture reports for this patient yet.
        </p>
      )}

      {state.status === "ready" && state.reports.length > 0 && (
        <ul className="mt-3 divide-y divide-[#EFE8D6]">
          {state.reports.map((r) => (
            <li key={r.reportId} className="flex items-center justify-between gap-3 py-2.5">
              <span className="min-w-0">
                <span className="block font-mono text-[12.5px] font-semibold text-[#141A33]">{r.reportId}</span>
                <span className="block text-[12.5px] text-[#5D6380]">
                  {r.assessmentDate ? formatReportDate(r.assessmentDate) : ""}
                  {r.clinician ? ` · ${r.clinician}` : ""}
                </span>
              </span>
              <button
                type="button"
                disabled={busyId !== null}
                onClick={() => onOpen(r.reportId)}
                className="h-9 flex-none rounded-lg border border-[#E3DCCB] bg-[#FFFDF7] px-3 text-[13px] font-semibold text-[#141A33] transition hover:bg-[#F3EEE2] disabled:opacity-50"
                data-testid="open-report"
              >
                {busyId === r.reportId ? "Opening..." : "Open"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function PreviousReports({
  patientId,
  version,
  onOpen,
  busyId,
}: {
  patientId: string
  /** Bumped after a new report is saved, to load the list again. */
  version: number
  onOpen: (reportId: string) => void
  busyId: string | null
}) {
  const [loaded, setLoaded] = useState<{ key: string; state: PreviousReportsState } | null>(null)
  // Bumped by "Try again".
  const [attempt, setAttempt] = useState(0)
  const key = `${patientId}:${version}:${attempt}`

  useEffect(() => {
    let cancelled = false
    loadPreviousReports(patientId).then((state) => {
      if (!cancelled) setLoaded({ key, state })
    })
    return () => {
      cancelled = true
    }
  }, [patientId, key])

  // A result for another patient or an older version is not shown.
  const state: PreviousReportsState = loaded && loaded.key === key ? loaded.state : { status: "loading" }

  return <PreviousReportsView state={state} onOpen={onOpen} onRetry={() => setAttempt((n) => n + 1)} busyId={busyId} />
}
