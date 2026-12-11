import { describe, expect, it, vi } from 'vitest'
import { Packer } from 'docx'
import JSZip from 'jszip'
import {
  chatService,
  createDocumentService,
  initialDrafts,
  scenarios,
} from './mock'
import { buildWordDocument } from './export'

describe('synthetic services and exports', () => {
  it('covers answer, evidence, missing, conflict and failure without fetching', async () => {
    vi.useFakeTimers()
    const fetch = vi.spyOn(globalThis, 'fetch')
    for (const [id, question] of scenarios) {
      const pending = chatService.send({
        question,
        division: 'CR',
        mode: id === 'evidence' ? 'evidence' : 'answer',
      })
      if (id === 'failure') {
        const rejected = expect(pending).rejects.toThrow('unavailable')
        await vi.runAllTimersAsync()
        await rejected
      } else {
        await vi.runAllTimersAsync()
        const result = await pending
        expect(result.status).toBe(
          (
            {
              evidence: 'retrieval_only',
              answered: 'answered',
              conflict: 'conflicting_sources',
              missing: 'insufficient_evidence',
            } as Record<string, string>
          )[id],
        )
        expect(result.draft).toBe(true)
      }
    }
    expect(fetch).not.toHaveBeenCalled()
    vi.useRealTimers()
  })
  it('saves provenance, reopens flags, and exports real Word XML with review notes', async () => {
    let drafts = initialDrafts()
    const service = createDocumentService(
      () => drafts,
      (value) => {
        drafts = value
      },
    )
    const id = drafts[0].document_id
    await service.updateSection(
      id,
      'section-0',
      '1. Synthetic revised step\n2. Another fictional step',
    )
    await service.resolveFlag(id, 'flag-0', true)
    await service.resolveFlag(id, 'flag-0', false)
    expect(
      (await service.load(id))?.sections[0].sources[0].source_uri,
    ).toContain('s3://example/')
    expect(await service.list()).toHaveLength(2)
    const buffer = await Packer.toArrayBuffer(buildWordDocument(drafts[0]))
    const zip = await JSZip.loadAsync(buffer)
    const xml = await zip.file('word/document.xml')!.async('string')
    expect(xml).toContain('DRAFT: advisory only')
    expect(xml).toContain('Heading1')
    expect(xml).toContain('Synthetic revised step')
    expect(xml).toContain('Unresolved review flags')
    expect(xml).toContain('Synthetic demonstration manual')
    expect(xml).toContain('Edited content')
    expect(xml).toContain('w:numPr')
  })
})
