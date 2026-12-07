import { describe, expect, it } from "vitest"
import { whatsAppLink } from "./api"

describe("whatsAppLink", () => {
  it("keeps a full E.164 number, Indian or international", () => {
    expect(whatsAppLink("https://wa.me/919876543210?text=hi")).toBe("https://wa.me/919876543210?text=hi")
    expect(whatsAppLink("https://wa.me/6581234567?text=hi")).toBe("https://wa.me/6581234567?text=hi")
    expect(whatsAppLink("https://wa.me/14155552671?text=hi")).toBe("https://wa.me/14155552671?text=hi")
  })

  it("opens WhatsApp's own picker when there is no number", () => {
    expect(whatsAppLink("https://wa.me/?text=hi")).toBe("https://wa.me/?text=hi")
  })

  it("ignores other hosts and empty input", () => {
    expect(whatsAppLink("https://example.com/919876543210")).toBe("")
    expect(whatsAppLink(undefined)).toBe("")
  })
})
