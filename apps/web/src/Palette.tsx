import { Search } from 'lucide-react'
import { useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router'
import { useT } from './i18n'
import { useInstruments } from './pages/shared'
import { Dialog } from './ui'

/** Jump to a page or an instrument from anywhere with Ctrl+K. */
export function Palette({ pages }: { pages: readonly (readonly [string, string])[] }) {
  const { t, code } = useT()
  const go = useNavigate()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [at, setAt] = useState(0)
  const { list } = useInstruments()
  useEffect(() => {
    const press = (e: globalThis.KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setText(''); setAt(0); setOpen((o) => !o) }
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
  const items = useMemo(() => {
    const q = text.trim().toLowerCase()
    const all = [
      ...pages.map(([to, label]) => ({ to, label, note: t('palette.page') })),
      ...list.map((i) => ({ to: `/market?i=${i.id}`, label: `${i.symbol} — ${i.name}`, note: code('asset', i.asset_class) })),
    ]
    return (q ? all.filter((x) => x.label.toLowerCase().includes(q)) : all).slice(0, 12)
  }, [text, pages, list, t, code])
  const choose = (i: number) => { const x = items[i]; if (x) { setOpen(false); void go(x.to) } }
  const keys = (e: KeyboardEvent) => {
    const by = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0
    if (by) { e.preventDefault(); setAt((at + by + items.length) % Math.max(items.length, 1)) }
    if (e.key === 'Enter') { e.preventDefault(); choose(at) }
  }
  return (
    <>
      <button type="button" onClick={() => { setText(''); setAt(0); setOpen(true) }} className="inline-flex min-h-10 items-center gap-2 rounded-md border border-line px-2.5 text-sm text-muted hover:bg-raised hover:text-ink md:min-w-56">
        <Search size={16} aria-hidden /> <span className="max-md:sr-only">{t('palette.hint')}</span> <kbd aria-hidden className="num ms-auto hidden text-xs md:inline">Ctrl K</kbd>
      </button>
      <Dialog title={t('palette.title')} open={open} onClose={() => setOpen(false)}>
        <input data-autofocus role="combobox" aria-expanded="true" aria-controls="palette-list" aria-activedescendant={items[at] ? `palette-${at}` : undefined} aria-label={t('palette.title')} className="control" value={text} onChange={(e) => { setText(e.target.value); setAt(0) }} onKeyDown={keys} />
        <ul id="palette-list" role="listbox" aria-label={t('palette.title')} className="mt-3 grid">
          {items.map((x, i) => (
            // The keyboard works on the input (arrows and Enter); the pointer is a second way.
            // eslint-disable-next-line jsx-a11y/click-events-have-key-events
            <li key={x.to} id={`palette-${i}`} role="option" aria-selected={i === at} onPointerMove={() => setAt(i)} onClick={() => choose(i)} className={`flex min-h-10 cursor-pointer items-center justify-between gap-3 rounded-md px-3 text-sm ${i === at ? 'bg-raised font-medium' : ''}`}><span className="truncate">{x.label}</span><span className="shrink-0 text-xs text-muted">{x.note}</span></li>
          ))}
        </ul>
        {items.length === 0 && <p role="status" className="mt-3 text-sm text-muted">{t('palette.nothing')}</p>}
      </Dialog>
    </>
  )
}
