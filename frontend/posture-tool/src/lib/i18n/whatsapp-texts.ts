/*
 * The WhatsApp texts of the posture tool (LANG-2b). Nothing is written here per language:
 * the texts come from the backend's public, cached i18n route (area "whatsapp"), the same
 * files the CRM and Psychosocial apps use. English is built in (en/whatsapp.json, kept equal
 * to the backend file by a backend test), so the message always works, also when the request
 * fails. A key a language lacks shows English for that key only.
 */
import english from "./en/whatsapp.json"

export type Texts = Record<string, string>
export type Vars = Record<string, string | number>

const API_ROOT = `${(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "")}/api/v1/i18n/public`

interface RegistryBody {
  version?: string
  languages?: { code: string; live?: boolean }[]
}

const loaded = new Map<string, Texts>()
const pending = new Map<string, Promise<boolean>>()

export function primaryCode(code: string | null | undefined): string | null {
  if (!code) return null
  const primary = code.trim().toLowerCase().replace("_", "-").split("-")[0]
  return /^[a-z]{2,3}$/.test(primary) ? primary : null
}

async function getJson<T>(url: string): Promise<T> {
  const signal = typeof AbortSignal !== "undefined" && "timeout" in AbortSignal ? AbortSignal.timeout(8000) : undefined
  const res = await fetch(url, { signal })
  if (!res.ok) throw new Error(String(res.status))
  return (await res.json()) as T
}

/** Loads the WhatsApp texts of a language once. True when ready; false keeps the message in English. */
export function loadWhatsAppTexts(code: string | null | undefined): Promise<boolean> {
  const lang = primaryCode(code)
  if (!lang || lang === "en") return Promise.resolve(true)
  let job = pending.get(lang)
  if (!job) {
    job = (async () => {
      const registry = await getJson<RegistryBody>(`${API_ROOT}/registry`)
      const offered = (registry.languages ?? []).some((l) => l.code === lang)
      if (!offered) return false
      const body = await getJson<Texts>(`${API_ROOT}/${registry.version ?? "v"}/${lang}/whatsapp`)
      loaded.set(lang, body)
      return true
    })().catch(() => {
      pending.delete(lang) // a later try may work
      return false
    })
    pending.set(lang, job)
  }
  return job
}

export function fill(value: string, vars: Vars): string {
  return value.replace(/\{(\w+)\}/g, (whole, name: string) => (name in vars ? String(vars[name]) : whole))
}

/** Text of a key in a language (when it has been loaded); a missing or blank key shows English. */
export function waText(code: string | null | undefined, key: string, vars?: Vars): string {
  const lang = primaryCode(code)
  const own = lang && lang !== "en" ? loaded.get(lang)?.[key] : undefined
  const found = own !== undefined && own.trim() !== "" ? own : (english as Texts)[key]
  return vars ? fill(found ?? key, vars) : (found ?? key)
}

export const testing = {
  reset() {
    loaded.clear()
    pending.clear()
  },
  set(code: string, texts: Texts) {
    loaded.set(code, texts)
  },
}
