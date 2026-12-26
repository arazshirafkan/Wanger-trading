import '@fontsource-variable/inter-tight'
import '@fontsource-variable/vazirmatn'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/600.css'
import './styles.css'
import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { queryClient } from './api/client'
import { App } from './App'
import { Failure, reloadAfterRelease } from './Failure'
import { loadLocale, usePrefs } from './i18n'

reloadAfterRelease()
await loadLocale(usePrefs.getState().locale)
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <Failure><App /></Failure>
    </QueryClientProvider>
  </StrictMode>,
)
