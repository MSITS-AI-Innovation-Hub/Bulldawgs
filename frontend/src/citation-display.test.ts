import { expect, it } from 'vitest'
import { readableSourceUrl, visibleReviewNotes } from './citation-display'

it('uses a dated eCFR reading page for source and runbook metadata', () => {
  expect(readableSourceUrl({ url: 'https://www.ecfr.gov/api/versioner/v1/full/2026-11-09/title-45.xml?part=75&section=75.303', label: '45 CFR' }))
    .toBe('https://www.ecfr.gov/on/2026-11-09/title-45/part-75/section-75.303')
})

it('preserves publisher webpages and original readable PDFs', () => {
  for (const url of ['https://www.example.gov/guidance/section-1', 'https://www.example.gov/rules/rule-1.pdf'])
    expect(readableSourceUrl({ url, label: 'Source' })).toBe(url)
})

it('hides generic and editorial notes and keeps the fuller version of a duplicate', () => {
  const discrepancy = 'Two draft sections list different coverage areas.'
  expect(visibleReviewNotes([
    '- Not provided: input required from the agency',
    '- TEST-0001: tense: revised verb tense',
    '- ' + discrepancy,
    '- ' + discrepancy + ' Confirmation remains outstanding.',
    '- ' + discrepancy + ' Confirmation remains outstanding.',
  ].join('\n'))).toBe(discrepancy + ' Confirmation remains outstanding.')
})
