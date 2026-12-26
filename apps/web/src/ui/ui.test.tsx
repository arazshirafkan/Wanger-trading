import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/client'
import { usePrefs } from '@/i18n'
import { ConfirmButton, ErrorNote, Field, Num, Pnl, Tabs } from '.'

beforeEach(() => usePrefs.setState({ locale: 'en' }))

describe('Num', () => {
  it('turns Persian input into plain digits', () => {
    const change = vi.fn()
    render(<Field label="Price"><Num value="" onChange={change} /></Field>)
    fireEvent.change(screen.getByLabelText('Price'), { target: { value: '۱۲٫۵' } })
    expect(change).toHaveBeenCalledWith('12.5')
  })
})

describe('Pnl', () => {
  it('carries its sign as text and not only as colour', () => {
    render(<><Pnl value="12.5" currency="USD" /><Pnl value="-3" currency="USD" /></>)
    expect(screen.getByText(/\+.*12\.50/)).toBeInTheDocument()
    expect(screen.getByText(/[-−].*3\.00/)).toBeInTheDocument()
  })
})

describe('ErrorNote', () => {
  it('translates the code and names the field', () => {
    render(<ErrorNote error={new ApiError(422, 'must_be_positive', 'raw server text', 'quantity', {}, 'abc-1')} />)
    expect(screen.getByRole('alert')).toHaveTextContent('This must be above zero.')
    expect(screen.getByRole('alert')).toHaveTextContent('Quantity')
    expect(screen.queryByText(/raw server text/)).not.toBeInTheDocument()
  })
  it('gives a reference to look up when the server failed', () => {
    render(<ErrorNote error={new ApiError(500, 'internal_error', 'x', null, {}, 'abc-1')} />)
    expect(screen.getByRole('alert')).toHaveTextContent('abc-1')
  })
})

describe('Tabs', () => {
  it('announces the selected view and switches by keyboard', async () => {
    function Demo() {
      const [v, set] = useState<'a' | 'b'>('a')
      return <Tabs label="t" value={v} onChange={set} tabs={[['a', 'One'], ['b', 'Two']]} />
    }
    render(<Demo />)
    await userEvent.tab()
    await userEvent.tab()
    await userEvent.keyboard('{Enter}')
    expect(screen.getByRole('button', { name: 'Two' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'One' })).toHaveAttribute('aria-pressed', 'false')
  })
})

describe('ConfirmButton', () => {
  it('does nothing until confirmed', async () => {
    HTMLDialogElement.prototype.showModal = function () { this.open = true }
    HTMLDialogElement.prototype.close = function () { this.open = false }
    const act = vi.fn()
    render(<ConfirmButton label="Delete" title="Delete it?" body="gone" onConfirm={act} />)
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(act).not.toHaveBeenCalled()
    await userEvent.click(screen.getAllByRole('button', { name: 'Delete' }).at(-1)!)
    expect(act).toHaveBeenCalledOnce()
  })
})
