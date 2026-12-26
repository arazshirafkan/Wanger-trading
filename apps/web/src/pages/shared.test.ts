import { expect, it } from 'vitest'
import { toTick } from './shared'

it('rounds a quoted price to what the contract accepts', () => {
  expect(toTick('50123.45678', '0.010000000000000000')).toBe('50123.46')
  expect(toTick('5012.37', '0.25')).toBe('5012.25')
  expect(toTick('1.084567', '0.00001')).toBe('1.08457')
  expect(toTick('101.4', '1')).toBe('101')
  expect(toTick('7.123', undefined)).toBe('7.123')
})
