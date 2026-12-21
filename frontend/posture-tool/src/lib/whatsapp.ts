// POS-3, 21 November 2026: share the report on WhatsApp the agreed way,
// wa.me with a prefilled text plus the PDF downloaded on the device for
// staff to attach. No public report link (L-4, DPDP consent, still open).
// Phone handling matches the CRM and Psychosocial apps: digits only, India
// code added when missing.

import { formatReportDate } from "./formatDate"
import { waText } from "./i18n/whatsapp-texts"
import type { PostureReport } from "@/types/posture"

export function normalisePhone(phone: string | null | undefined): string | null {
  const digits = (phone ?? "").replace(/\D/g, "")
  // The API stores E.164 (+ and the country code): those digits are used as they are.
  if ((phone ?? "").trim().startsWith("+") && digits.length >= 8) return digits
  if (digits.length < 10) return null
  return digits.startsWith("91") && digits.length > 10 ? digits : `91${digits.slice(-10)}`
}

// No grades or findings in the chat bubble (same rule as the Psychosocial
// report message): only who, which clinic, which date, the Patient ID (the
// clinic's CRM ID, POS-10) and that a PDF follows.
export function reportMessage(report: PostureReport, lang?: string | null): string {
  const first = (report.patient?.name ?? "").trim().split(/\s+/)[0] ?? ""
  const clinic = report.branding?.clinicName?.trim()
  const date = formatReportDate(report.patient?.assessmentDate)
  const patientId = report.patient?.caseRef?.trim()
  // The date stays as English-month Latin text with digits 0-9 (as on the PDF), isolated so a
  // right to left message does not turn it round.
  const rtl = RTL.test(waText(lang, "wa.pos.closing"))
  const iso = (v: string) => (rtl ? isolate(v) : v)
  const body = clinic
    ? date
      ? waText(lang, "wa.pos.bodyClinicDate", { clinic: iso(clinic), date: iso(date) })
      : waText(lang, "wa.pos.bodyClinic", { clinic: iso(clinic) })
    : date
      ? waText(lang, "wa.pos.bodyDate", { date: iso(date) })
      : waText(lang, "wa.pos.body")
  return [
    first ? waText(lang, "wa.hi", { firstName: iso(first) }) : waText(lang, "wa.hiNoName"),
    body,
    ...(patientId ? [waText(lang, "wa.patientId", { id: iso(patientId) })] : []),
    waText(lang, "wa.pos.closing"),
  ].join("\n\n")
}

const RTL = /[\u0590-\u08FF]/

// Left to right isolate around a Latin date or number inside a right to left message.
function isolate(value: string): string {
  return `\u2066${value}\u2069`
}

// With no number, wa.me opens WhatsApp's own contact picker.
export function whatsappUrl(phone: string | null, text: string): string {
  return `https://wa.me/${phone ?? ""}?text=${encodeURIComponent(text)}`
}
