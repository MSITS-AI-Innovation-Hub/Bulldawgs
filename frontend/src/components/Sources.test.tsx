import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import userEvent from '@testing-library/user-event'
import Sources from './Sources'
import { source } from '../mock'

it('keeps evidence and public links while hiding storage locations, including saved review notes', () => {
  const { container } = render(<Sources citations={[{
    ...source,
    url: 'https://example.org/statute',
    review_notes: 'Conflicting district scope. Source: s3://private-bucket/content/sources/Original Draft.docx . Agency confirmation required.',
  }]} />)
  expect(container.textContent).not.toContain('s3://')
  expect(container.textContent).not.toContain('private-bucket')
  expect(screen.queryByText('Source reference')).not.toBeInTheDocument()
  expect(screen.getByText(source.excerpt)).toBeInTheDocument()
  expect(screen.getByText(/Original Draft.docx/)).toHaveTextContent('Agency confirmation required.')
  expect(screen.getByRole('link', { name: 'Open original source' })).toHaveAttribute('href', 'https://example.org/statute')
})


it('shows selected quotations and a readable source name instead of the full passage', () => {
  const label = 'Program Evaluation — Processes > Routine Case Review of Program A and Program B'
  const { container } = render(<Sources citations={[{ ...source, label,
    excerpt: 'Long surrounding source text that should not display.',
    quotes: ['The reviewer records the result.'],
  }]} />)
  expect(screen.getByText(`[1] ${label}`)).toBeInTheDocument()
  expect(container.querySelector('blockquote')).toHaveTextContent('The reviewer records the result.')
  expect(screen.queryByText(/Long surrounding source text/)).not.toBeInTheDocument()
})

it('labels older or evidence-only passages and collapses long text', async () => {
  const user = userEvent.setup()
  const excerpt = 'Opening source context. '.repeat(30) + 'Final condition.'
  render(<Sources citations={[{ ...source, excerpt }]} />)
  expect(screen.getByText('Retrieved passage — not a selected quotation')).toBeInTheDocument()
  expect(screen.queryByText(/Final condition/)).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Show full retrieved passage' }))
  expect(screen.getByText(excerpt)).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Show less' }))
  expect(screen.queryByText(excerpt)).not.toBeInTheDocument()
})


it('hides formatting-only notes and internal fields while preserving source limitations and dates', () => {
  const { rerender } = render(<Sources citations={[{ ...source,
    review_notes: '- PE-0014: formatting: removed stray characters',
    metadata: { has_review_notes: 'true', source_version: 'internal-version', approval_status: 'not_approved' },
  }]} />)
  expect(screen.queryByText(/removed stray characters|Source note:|internal-version|not_approved|has review notes/)).not.toBeInTheDocument()
  rerender(<Sources citations={[{ ...source,
    review_notes: '- PE-0014: formatting: removed stray characters\nConflicting accounts require confirmation.',
    metadata: { edition_as_displayed: '2025', currency_status: 'not_certified_current', retrieved_at_recorded: '2026-11-12T02:04:34.042912+00:00' },
  }]} />)
  expect(screen.getByText(/Conflicting accounts require confirmation/)).toBeInTheDocument()
  expect(screen.queryByText(/removed stray characters/)).not.toBeInTheDocument()
  expect(screen.getByText('Recorded edition: 2025')).toBeInTheDocument()
  expect(screen.getByText('Updates since this copy was collected have not been verified.')).toBeInTheDocument()
  expect(screen.getByText('Source retrieved: 2026-11-12')).toBeInTheDocument()
  expect(screen.queryByText(/02:04:34|Source currency:/)).not.toBeInTheDocument()
})


it('links eCFR API citations to a dated readable section page and shows every quotation', () => {
  const quotes = Array.from({ length: 6 }, (_, i) => `Original supporting quotation ${i + 1}.`)
  render(<Sources citations={[{ ...source, label: '2 CFR § 200.303', type: 'authority', quotes,
    url: 'https://www.ecfr.gov/api/versioner/v1/full/2026-11-09/title-2.xml?part=200',
  }]} />)
  expect(screen.getByRole('link', { name: 'Open original source' })).toHaveAttribute('href',
    'https://www.ecfr.gov/on/2026-11-09/title-2/part-200/section-200.303')
  for (const quote of quotes) expect(screen.getByText(quote)).toBeInTheDocument()
})
