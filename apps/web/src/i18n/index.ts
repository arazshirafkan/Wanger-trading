import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import en from './en'
import fa from './fa'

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
export const messages: Record<Locale, Record<string, string>> = { en: flatten(en), fa: flatten(fa) }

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
      set: (p) => set(p),
    }),
    { name: 'wanger-prefs' },
  ),
)

export function translate(locale: Locale, key: string, params?: Params): string | undefined {
  return messages[locale][key]?.replace(/\{(\w+)\}/g, (_, k: string) => String(params?.[k] ?? '—'))
}

/** Typed translation, plus `code` for server codes that may be newer than this client. */
export function useT() {
  const locale = usePrefs((s) => s.locale)
  const t = (key: Key, params?: Params): string => translate(locale, key, params)!
  const code = (group: string, value: string | null | undefined, params?: Params): string =>
    value == null ? '—' : (translate(locale, `${group}.${value}`, params) ?? value.replaceAll('_', ' '))
  return { t, code, locale }
}
