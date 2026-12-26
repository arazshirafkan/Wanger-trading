import { Component, type ReactNode } from 'react'
import { useT } from './i18n'
import { Button, Empty } from './ui'

function Failed() {
  const { t } = useT()
  return (
    <div role="alert" className="mx-auto max-w-lg p-6">
      <Empty title={t('app.failed')} action={<Button className="mt-2" onClick={() => location.reload()}>{t('app.reload')}</Button>}>{t('app.failed_body')}</Empty>
    </div>
  )
}

/** Shows what to do when a page breaks, instead of an empty screen. A new `where` gives the next page a fresh start. */
export class Failure extends Component<{ where?: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError = () => ({ failed: true })
  componentDidUpdate(before: { where?: string }) {
    if (this.state.failed && before.where !== this.props.where) this.setState({ failed: false })
  }
  render() {
    return this.state.failed ? <Failed /> : this.props.children
  }
}

const KEY = 'wanger-reloaded'
/** After a release the parts of the previous version are gone: a tab that was left open loads the new version, once. */
export function reloadAfterRelease() {
  addEventListener('vite:preloadError', () => {
    if (Date.now() - Number(sessionStorage.getItem(KEY) ?? 0) < 60_000) return
    sessionStorage.setItem(KEY, String(Date.now()))
    location.reload()
  })
}
