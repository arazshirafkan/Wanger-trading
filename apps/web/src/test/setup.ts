import { loadLocale } from '@/i18n'
import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(cleanup)

// Tests read both languages; the page itself downloads only the one in use.
await Promise.all([loadLocale('en'), loadLocale('fa')])
