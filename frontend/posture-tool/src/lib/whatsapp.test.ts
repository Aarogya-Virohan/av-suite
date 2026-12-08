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
