import { useT } from '@/i18n'
import { LinkButton, Page } from '@/ui'

export function NotFound() {
  const { t } = useT()
  return <Page title={t('notfound.title')} intro={t('notfound.body')}><div><LinkButton to="/">{t('nav.overview')}</LinkButton></div></Page>
}
