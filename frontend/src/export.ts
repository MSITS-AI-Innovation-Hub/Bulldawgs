import { Document, HeadingLevel, Packer, Paragraph, TextRun } from 'docx'
import type { Draft } from './types'
export function buildWordDocument(draft: Draft) {
  return new Document({
    title: draft.title,
    creator: 'Program Integrity frontend demonstration',
    description: 'Synthetic draft for demonstration only',
    sections: [
      {
        children: [
          new Paragraph({ text: draft.title, heading: HeadingLevel.TITLE }),
          new Paragraph('DRAFT: advisory only · DEMO — synthetic data'),
          new Paragraph(
            `Status: ${draft.status}. Final approval remains outside this demo.`,
          ),
          ...draft.sections.flatMap((section) => [
            new Paragraph({
              text: section.heading,
              heading: HeadingLevel.HEADING_1,
            }),
            ...(section.edited
              ? [new Paragraph('Edited content — agency review required')]
              : []),
            ...section.text.split('\n').map((line) =>
              /^\d+[.)]\s/.test(line)
                ? new Paragraph({
                    text: line.replace(/^\d+[.)]\s/, ''),
                    numbering: { reference: 'steps', level: 0 },
                  })
                : new Paragraph({ children: [new TextRun(line)] }),
            ),
            ...section.sources.map(
              (s) =>
                new Paragraph(
                  `Source: ${s.label} — ${s.review_notes}${s.url ? ` — ${s.url}` : ''}`,
                ),
            ),
          ]),
          new Paragraph({
            text: 'Unresolved review flags',
            heading: HeadingLevel.HEADING_1,
          }),
          ...(draft.flags.some((f) => !f.resolved)
            ? draft.flags
                .filter((f) => !f.resolved)
                .map((f) => new Paragraph(`${f.type}: ${f.message}`))
            : [
                new Paragraph(
                  'No unresolved demo flags. This does not imply approval.',
                ),
              ]),
        ],
      },
    ],
    numbering: {
      config: [
        {
          reference: 'steps',
          levels: [{ level: 0, format: 'decimal', text: '%1.', start: 1 }],
        },
      ],
    },
  })
}
export async function exportWord(draft: Draft) {
  const blob = await Packer.toBlob(buildWordDocument(draft))
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${draft.title.replace(/[^a-z0-9-]/gi, '_') || 'draft'}.docx`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
