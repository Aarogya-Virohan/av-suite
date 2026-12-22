import { afterEach, describe, expect, it, vi } from "vitest"
import { loadWhatsAppTexts, testing, waText } from "./whatsapp-texts"

afterEach(() => {
  testing.reset()
  vi.unstubAllGlobals()
})

describe("waText", () => {
  it("is English for English, an unknown code and a language not loaded", () => {
    expect(waText("en", "wa.hiNoName")).toBe("Hi,")
    expect(waText("xx", "wa.hiNoName")).toBe("Hi,")
    expect(waText(null, "wa.patientId", { id: "A1" })).toBe("Patient ID: A1")
  })
  it("falls back to English for a blank or missing key", () => {
    testing.set("hi", { "wa.hiNoName": "  " })
    expect(waText("hi", "wa.hiNoName")).toBe("Hi,")
    expect(waText("hi", "wa.pos.closing")).toContain("next session")
  })
})

describe("loadWhatsAppTexts", () => {
  it("fetches the registry version, then the whatsapp area, once", async () => {
    const fetchMock = vi.fn(async (url: string) =>
      url.endsWith("/registry")
        ? { ok: true, json: async () => ({ version: "v7", languages: [{ code: "hi" }] }) }
        : { ok: true, json: async () => ({ "wa.hiNoName": "नमस्ते," }) },
    )
    vi.stubGlobal("fetch", fetchMock)
    expect(await loadWhatsAppTexts("hi")).toBe(true)
    expect(await loadWhatsAppTexts("hi-IN")).toBe(true)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(String(fetchMock.mock.calls[1][0])).toContain("/api/v1/i18n/public/v7/hi/whatsapp")
    expect(waText("hi", "wa.hiNoName")).toBe("नमस्ते,")
  })
  it("stays English when the request fails or the language is not offered", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 500, json: async () => ({}) })))
    expect(await loadWhatsAppTexts("ta")).toBe(false)
    expect(waText("ta", "wa.hiNoName")).toBe("Hi,")
    expect(await loadWhatsAppTexts("en")).toBe(true)
  })
})
