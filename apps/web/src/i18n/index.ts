import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type en from './en'

export type Locale = 'en' | 'fa'
export type Calendar = 'gregorian' | 'persian'
type Paths<T, P extends string = ''> = { [K in keyof T & string]: T[K] extends string ? `${P}${K}` : Paths<T[K], `${P}${K}.`> }[keyof T & string]
export type Key = Paths<typeof en>
export type Params = Record<string, unknown>

function flatten(tree: object, prefix = '', out: Record<string, string> = {}): Record<string, string> {
  for (const [k, v] of Object.entries(tree)) {
    if (typeof v === 'string') out[prefix + k] = v
    else flatten(v as object, `${prefix}${k}.`, out)
  }
  return out
}
export const messages: Partial<Record<Locale, Record<string, string>>> = {}
/** Only the language in use is downloaded. Call this once before the first render. */
export async function loadLocale(locale: Locale) {
  messages[locale] ??= flatten((await (locale === 'fa' ? import('./fa') : import('./en'))).default)
}

interface Prefs {
  locale: Locale
  calendar: Calendar
  timezone: string
  theme: 'system' | 'light' | 'dark'
  set: (p: Partial<Omit<Prefs, 'set'>>) => void
}
export const usePrefs = create<Prefs>()(
  persist(
    (set) => ({
      locale: globalThis.navigator?.language?.startsWith('fa') ? 'fa' : 'en',
      calendar: globalThis.navigator?.language?.startsWith('fa') ? 'persian' : 'gregorian',
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      theme: 'system',
      // A new language is shown once its texts are here.
      set: (p) => { if (p.locale && !messages[p.locale]) void loadLocale(p.locale).then(() => set(p)); else set(p) },
    }),
    { name: 'wanger-prefs' },
  ),
)

export function translate(locale: Locale, key: string, params?: Params): string | undefined {
  return messages[locale]?.[key]?.replace(/\{(\w+)\}/g, (_, k: string) => {
    const value = String(params?.[k] ?? '—')
    // Inside right-to-left text a sign would jump to the other side of its number.
    return locale === 'fa' && /^[+\-−]\d/.test(value) ? `\u2066${value}\u2069` : value
  })
}

/** Typed translation, plus `code` for server codes that may be newer than this client. */
export function useT() {
  const locale = usePrefs((s) => s.locale)
  const t = (key: Key, params?: Params): string => translate(locale, key, params)!
  const code = (group: string, value: string | null | undefined, params?: Params): string =>
    value == null ? '—' : (translate(locale, `${group}.${value}`, params) ?? value.replaceAll('_', ' '))
  return { t, code, locale }
}
