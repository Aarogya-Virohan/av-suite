import { describe, expect, it } from "vitest"
import { normalisePhone, whatsappUrl } from "./whatsapp"

describe("normalisePhone", () => {
  it("gives the digits with the country code for a stored E.164 number", () => {
    expect(normalisePhone("+919876543210")).toBe("919876543210")
    expect(normalisePhone("+14155552671")).toBe("14155552671")
    expect(normalisePhone("+44 20 7183 8750")).toBe("442071838750")
  })

  it("still adds India to an Indian number typed without a code", () => {
    expect(normalisePhone("98765 43210")).toBe("919876543210")
    expect(normalisePhone("09876543210")).toBe("919876543210")
  })

  it("gives nothing for a number that is too short", () => {
    expect(normalisePhone("12345")).toBeNull()
    expect(normalisePhone(null)).toBeNull()
  })

  it("builds a digits-only wa.me link", () => {
    expect(whatsappUrl("919876543210", "hi")).toBe("https://wa.me/919876543210?text=hi")
  })
})

import { reportMessage } from "./whatsapp"
import { testing } from "./i18n/whatsapp-texts"
import type { PostureReport } from "@/types/posture"

const report = {
  patient: { name: "Priya Sharma", caseRef: "SPC-000007", assessmentDate: "2026-12-19" },
  branding: { clinicName: "Grove Physio" },
} as unknown as PostureReport

describe("reportMessage", () => {
  it("is the same English text as before, with no hidden characters", () => {
    const text = reportMessage(report)
    expect(text).toBe(
      [
        "Hi Priya,",
        "Your posture assessment report from Grove Physio dated 19 Dec 2026 is attached as a PDF.",
        "Patient ID: SPC-000007",
        "Please go through it and bring any questions to your next session.",
      ].join("\n\n"),
    )
  })

  it("uses the language texts once loaded and English for a key it lacks", () => {
    testing.reset()
    testing.set("hi", { "wa.hi": "नमस्ते {firstName},", "wa.pos.bodyClinicDate": "{clinic} {date}" })
    const text = reportMessage(report, "hi-IN")
    expect(text.split("\n\n")[0]).toBe("नमस्ते Priya,")
    expect(text.split("\n\n")[1]).toBe("Grove Physio 19 Dec 2026")
    expect(text).toContain("Patient ID: SPC-000007")
    testing.reset()
  })

  it("isolates the Latin name, clinic and date in a right to left message", () => {
    testing.reset()
    testing.set("ur", { "wa.hi": "السلام {firstName}", "wa.pos.closing": "شکریہ", "wa.pos.bodyClinicDate": "{clinic} {date}" })
    const text = reportMessage(report, "ur")
    expect(text).toContain("\u2066Priya\u2069")
    expect(text).toContain("\u2066Grove Physio\u2069 \u20662026-12-19".replace("2026-12-19", "19 Dec 2026") + "\u2069")
    testing.reset()
  })

  it("is English for a language that is not loaded", () => {
    testing.reset()
    expect(reportMessage(report, "ta")).toBe(reportMessage(report))
  })
})
