import clsx from 'clsx'
import { AlertTriangle, CheckCircle2, Info, LoaderCircle, X, XCircle } from 'lucide-react'
import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { Link } from 'react-router'
import { create } from 'zustand'
import type { ApiError } from '@/api/client'
import { useT } from '@/i18n'
import { formatMoney, normaliseNumber, type Numeric } from '@/i18n/format'

type Tone = 'neutral' | 'good' | 'bad' | 'warn' | 'info'
const TONES: Record<Tone, string> = {
  neutral: 'bg-raised text-muted border-line',
  good: 'bg-good-soft text-up border-transparent',
  bad: 'bg-bad-soft text-down border-transparent',
  warn: 'bg-brass-soft text-brass border-transparent',
  info: 'bg-info-soft text-info border-transparent',
}

const BUTTON = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-md px-3.5 text-sm font-medium transition-colors disabled:opacity-55'
const VARIANTS = {
  primary: 'bg-primary text-inverse hover:bg-primary-hover',
  secondary: 'border border-line-strong bg-surface text-ink hover:bg-raised',
  ghost: 'text-ink hover:bg-raised',
  danger: 'border border-down bg-surface text-down hover:bg-bad-soft',
}
type Variant = keyof typeof VARIANTS

export function Button({ variant = 'primary', busy, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button type="button" {...rest} disabled={rest.disabled || busy} aria-busy={busy || undefined} className={clsx(BUTTON, VARIANTS[variant], className)}>
      {busy && <LoaderCircle size={16} className="animate-spin" aria-hidden />}
      {children}
    </button>
  )
}
export function LinkButton({ to, variant = 'primary', children }: { to: string; variant?: Variant; children: ReactNode }) {
  return <Link to={to} className={clsx(BUTTON, VARIANTS[variant])}>{children}</Link>
}
export function IconButton({ label, children, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" aria-label={label} title={label} {...rest} className={clsx('inline-grid size-10 shrink-0 place-items-center rounded-md text-muted hover:bg-raised hover:text-ink disabled:opacity-50', className)}>
      {children}
    </button>
  )
}

export function Page({ title, intro, actions, children }: { title: string; intro?: string; actions?: ReactNode; children: ReactNode }) {
  const { t } = useT()
  useEffect(() => {
    document.title = `${title} · ${t('app.name')}`
  })
  return (
    <div className="mx-auto grid w-full max-w-[1400px] grid-cols-[minmax(0,1fr)] gap-5 p-4 md:p-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {intro && <p className="prose-w mt-1 text-sm text-muted">{intro}</p>}
        </div>
        {actions && <div className="no-print flex flex-wrap items-center gap-2">{actions}</div>}
      </header>
      {children}
    </div>
  )
}

export function Card({ title, note, actions, children, className }: { title?: ReactNode; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={clsx('min-w-0 rounded-lg border border-line bg-surface p-4', className)}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div>
            {title && <h2 className="font-semibold">{title}</h2>}
            {note && <p className="prose-w text-sm text-muted">{note}</p>}
          </div>
          {actions && <div className="no-print flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  )
}

export const Badge = ({ tone = 'neutral', children, title }: { tone?: Tone; children: ReactNode; title?: string }) => (
  <span title={title} className={clsx('inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-xs font-medium', TONES[tone])}>{children}</span>
)

const NOTICE_ICONS = { neutral: Info, info: Info, good: CheckCircle2, warn: AlertTriangle, bad: XCircle }
export function Notice({ tone = 'info', children, role }: { tone?: Tone; children: ReactNode; role?: 'alert' | 'status' }) {
  const Icon = NOTICE_ICONS[tone]
  return (
    <div role={role} className={clsx('flex gap-2.5 rounded-md border p-3 text-sm', TONES[tone])}>
      <Icon size={18} className="mt-0.5 shrink-0" aria-hidden />
      <div className="min-w-0 text-ink">{children}</div>
    </div>
  )
}

/** A translated error with its field and support reference. */
export function ErrorNote({ error }: { error: ApiError | null | undefined }) {
  const { t, code } = useT()
  if (!error) return null
  const params = Object.fromEntries(
    Object.entries(error.params).map(([k, v]) => [k, Array.isArray(v) ? v.map((x) => code('check', String(x))).join('، ') : k === 'limit_key' ? code('limit', String(v)) : v]),
  )
  return (
    <Notice tone="bad" role="alert">
      <p>{code('error', error.code, params)}</p>
      {error.field && <p className="text-muted">{t('common.field')}: {code('field', error.field)}</p>}
      {error.status >= 500 && error.requestId && <p className="text-xs text-muted">{t('common.reference')}: <span className="num">{error.requestId}</span></p>}
    </Notice>
  )
}

/** Loading, error and empty states in one place. */
export function Load<T>({ q, children, empty }: { q: { data: T | undefined; error: ApiError | null; isPending: boolean; isFetching?: boolean; refetch?: () => unknown }; children: (data: T) => ReactNode; empty?: ReactNode | ((data: T) => ReactNode) }) {
  const { t } = useT()
  if (q.data === undefined || q.data === null) {
    if (q.error)
      return (
        <div className="grid justify-items-start gap-2">
          <ErrorNote error={q.error} />
          {q.refetch && <Button variant="secondary" onClick={() => q.refetch?.()}>{t('common.retry')}</Button>}
        </div>
      )
    return (
      <div role="status" className="grid gap-2 py-2">
        <span className="sr-only">{t('common.loading')}</span>
        <span className="h-4 w-2/3 animate-pulse rounded bg-raised" />
        <span className="h-4 w-1/2 animate-pulse rounded bg-raised" />
      </div>
    )
  }
  const e = typeof empty === 'function' ? empty(q.data) : Array.isArray(q.data) && q.data.length === 0 ? empty : null
  return <>{e || children(q.data)}</>
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="grid justify-items-start gap-2 rounded-md border border-dashed border-line-strong p-5">
      <p className="font-medium">{title}</p>
      {children && <div className="prose-w text-sm text-muted">{children}</div>}
      {action}
    </div>
  )
}

export function Field({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={clsx('grid min-w-0 content-start gap-1 text-sm', className)}>
      <span className="font-medium">{label}</span>
      {children}
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </label>
  )
}
export const Input = ({ className, ...p }: InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={clsx('control', className)} />
export const Area = ({ className, ...p }: TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea rows={3} {...p} className={clsx('control', className)} />
export function Num({ value, onChange, ...p }: Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'value'> & { value: string; onChange: (v: string) => void }) {
  const bad = value !== '' && !/^-?\d*\.?\d*$/.test(value)
  return <input {...p} inputMode="decimal" autoComplete="off" value={value} aria-invalid={bad || undefined} onChange={(e) => onChange(normaliseNumber(e.target.value))} className={clsx('control num', p.className)} />
}
export function Select({ options, onChange, className, ...p }: Omit<SelectHTMLAttributes<HTMLSelectElement>, 'onChange'> & { options: readonly (readonly [string, string])[]; onChange: (v: string) => void }) {
  return (
    <select {...p} onChange={(e) => onChange(e.target.value)} className={clsx('control', className)}>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  )
}
export function Check({ label, ...p }: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode }) {
  return (
    <label className="flex min-h-10 items-center gap-2 text-sm">
      <input type="checkbox" {...p} className="size-4 accent-[var(--brass)]" />
      <span>{label}</span>
    </label>
  )
}

export function Stat({ label, children, note }: { label: string; children: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-lg font-semibold break-words">{children}</dd>
      {note && <dd className="text-xs text-muted">{note}</dd>}
    </div>
  )
}
export const Stats = ({ children }: { children: ReactNode }) => <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-[repeat(auto-fit,minmax(9rem,1fr))]">{children}</dl>

/** Sign is written, not only coloured. */
export function Pnl({ value, currency, text }: { value: Numeric; currency?: string | null; text?: string }) {
  const n = Number(value)
  return <span className={clsx('num', value != null && (n > 0 ? 'text-up' : n < 0 ? 'text-down' : ''))}>{text ?? formatMoney(value, currency, true)}</span>
}
export const N = ({ children }: { children: ReactNode }) => <span className="num">{children}</span>

export interface Column<T> { head: string; cell: (row: T) => ReactNode; end?: boolean }
export function Table<T>({ rows, columns, id, caption }: { rows: T[]; columns: Column<T>[]; id: (row: T, i: number) => string; caption: string }) {
  return (
    <div className="overflow-x-auto" role="region" aria-label={caption} tabIndex={0}>
      <table className="w-full border-collapse text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line-strong text-xs text-muted">
            {columns.map((c, i) => <th key={i} scope="col" className={clsx('whitespace-nowrap px-2 py-2 font-medium', c.end ? 'text-end' : 'text-start')}>{c.head}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={id(r, i)} className="border-b border-line last:border-0 hover:bg-raised">
              {columns.map((c, j) => <td key={j} className={clsx('px-2 py-2 align-top', c.end && 'text-end')}>{c.cell(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Tabs<K extends string>({ tabs, value, onChange, label }: { tabs: readonly (readonly [K, string])[]; value: K; onChange: (k: K) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="no-print flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map(([k, text]) => (
        <button key={k} type="button" aria-pressed={k === value} onClick={() => onChange(k)} className={clsx('min-h-10 whitespace-nowrap border-b-2 px-3 text-sm font-medium', k === value ? 'border-brass text-ink' : 'border-transparent text-muted hover:text-ink')}>
          {text}
        </button>
      ))}
    </div>
  )
}

export function Dialog({ title, open, onClose, children, wide }: { title: string; open: boolean; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const { t } = useT()
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const d = ref.current
    if (open && d && !d.open) {
      d.showModal()
      // Without this the browser picks the close button.
      d.querySelector<HTMLElement>('[data-autofocus]')?.focus()
    }
    if (!open && d?.open) d.close()
  }, [open])
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby={id} className={clsx('m-auto max-h-[92dvh] w-[calc(100vw-2rem)] overflow-y-auto rounded-lg border border-line bg-surface p-5 text-ink backdrop:bg-black/50', wide ? 'max-w-4xl' : 'max-w-lg')}>
      {open && (
        <>
          <div className="mb-4 flex items-start justify-between gap-3">
            <h2 id={id} className="text-lg font-semibold">{title}</h2>
            <IconButton label={t('common.close')} onClick={onClose} className="-me-2 -mt-2"><X size={18} /></IconButton>
          </div>
          {children}
        </>
      )}
    </dialog>
  )
}

export function ConfirmButton({ label, title, body, onConfirm, busy, children }: { label: string; title: string; body: ReactNode; onConfirm: () => void; busy?: boolean; children?: ReactNode }) {
  const { t } = useT()
  const [open, setOpen] = useState(false)
  return (
    <>
      {children ? <IconButton label={label} onClick={() => setOpen(true)}>{children}</IconButton> : <Button variant="danger" onClick={() => setOpen(true)}>{label}</Button>}
      <Dialog title={title} open={open} onClose={() => setOpen(false)}>
        <div className="text-sm text-muted">{body}</div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setOpen(false)}>{t('common.cancel')}</Button>
          <Button variant="danger" busy={busy} onClick={() => { onConfirm(); setOpen(false) }}>{label}</Button>
        </div>
      </Dialog>
    </>
  )
}

interface Toast { id: number; text: string; tone: Tone }
const useToasts = create<{ items: Toast[] }>(() => ({ items: [] }))
let nextToast = 0
export function toast(text: string, tone: Tone = 'good') {
  const id = ++nextToast
  useToasts.setState((s) => ({ items: [...s.items, { id, text, tone }] }))
  setTimeout(() => useToasts.setState((s) => ({ items: s.items.filter((x) => x.id !== id) })), 5000)
}
export function Toasts() {
  const items = useToasts((s) => s.items)
  return (
    <div role="status" aria-live="polite" className="no-print pointer-events-none fixed inset-x-4 bottom-4 z-50 grid justify-items-end gap-2">
      {items.map((x) => <div key={x.id} className="rounded-md border border-line-strong bg-surface px-4 py-3 text-sm shadow-lg">{x.text}</div>)}
    </div>
  )
}

/** The product's signature: a graduated scale, used wherever a value is read against a limit. */
export function Scale({ value, limit, label, tone = 'brass' }: { value: number; limit?: number; label: string; tone?: 'brass' | 'up' | 'down' }) {
  const top = limit ? Math.max(limit * 1.25, value) : 1
  const at = (x: number) => `${Math.min(Math.max(x / top, 0), 1) * 100}%`
  return (
    <div role="img" aria-label={label} className="relative h-5">
      <div className="absolute inset-x-0 bottom-0 h-1 rounded bg-line" />
      <div className="absolute bottom-0 start-0 h-1 rounded" style={{ width: at(value), background: `var(--${tone})` }} />
      {Array.from({ length: 21 }, (_, i) => <span key={i} className="absolute bottom-1.5 w-px bg-line-strong" style={{ insetInlineStart: `${i * 5}%`, height: i % 5 ? 4 : 9 }} />)}
      {limit !== undefined && <span className="absolute bottom-0 h-5 w-0.5 bg-ink" style={{ insetInlineStart: at(limit) }} />}
    </div>
  )
}

export function Pager({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (offset: number) => void }) {
  const { t } = useT()
  if (total <= limit) return null
  return (
    <nav aria-label={t('common.pages')} className="mt-3 flex items-center justify-between gap-2 text-sm text-muted">
      <N>{offset + 1}–{Math.min(offset + limit, total)} / {total}</N>
      <span className="flex gap-2">
        <Button variant="secondary" disabled={offset === 0} onClick={() => onChange(Math.max(offset - limit, 0))}>{t('common.previous')}</Button>
        <Button variant="secondary" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>{t('common.next')}</Button>
      </span>
    </nav>
  )
}
