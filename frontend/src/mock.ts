import type { ChatRequest, ChatResponse, Citation, Draft } from './types'

export const demoCredentials = { username: 'demo', password: 'Demo-only-2026!' }
export const templates = {
  procedure: 'Procedure',
  kickoff: 'Routine review kickoff',
} as const
export const scenarios = [
  ['evidence', 'Show the synthetic checklist'],
  ['answered', 'Summarize the synthetic checklist'],
  ['conflict', 'Compare the conflicting synthetic copies'],
  ['missing', 'Ask about an undocumented task'],
  ['failure', 'Simulate a service failure'],
] as const
export const source: Citation = {
  id: 'S1',
  label: 'Synthetic demonstration manual · Checklist',
  type: 'manual',
  source_uri: 's3://example/retrieval/dev/manual/TEST.md',
  url: null,
  excerpt:
    'This fictional checklist asks reviewers to record a task title and an owner. It is demonstration content, not an agency procedure.',
  review_notes:
    'Demonstration only. Another fictional copy describes a different checklist.',
  metadata: {
    approval_status: 'Draft',
    source_version: 'demo-1',
    currency_status: 'Synthetic; not legal guidance',
  },
}
export const delay = () =>
  new Promise<void>((resolve) => setTimeout(resolve, 350))
export const chatService = {
  async send(request: ChatRequest): Promise<ChatResponse> {
    await delay()
    if (!request.question.trim() || request.question.length > 1000)
      throw new Error('Enter a question between 1 and 1,000 characters.')
    const scenario = scenarios.find(
      ([, text]) => text === request.question,
    )?.[0]
    if (scenario === 'failure')
      throw new Error(
        'The demonstration service is unavailable. Your question is retained; try again or choose another example.',
      )
    const citations = [
      {
        ...source,
        metadata: { ...source.metadata, division: request.division },
      },
    ]
    if (!scenario || scenario === 'missing')
      return {
        answer:
          'The synthetic sources do not establish this procedure. Consult an agency reviewer.',
        citations: [],
        draft: true,
        generated: false,
        status: 'insufficient_evidence',
      }
    if (request.mode === 'evidence')
      return {
        answer:
          'Retrieved synthetic passages are shown below. They have not been synthesized into an answer.',
        citations,
        draft: true,
        generated: false,
        status: 'retrieval_only',
      }
    if (scenario === 'conflict')
      return {
        answer:
          'The fictional copies disagree about the checklist. Agency confirmation would be needed for a real discrepancy. [S1] [S2]',
        citations: [
          ...citations,
          {
            ...source,
            id: 'S2',
            label: 'Synthetic alternate checklist',
            excerpt:
              'This fictional alternate checklist asks for a task title, owner, and review date.',
          },
        ],
        draft: true,
        generated: true,
        status: 'conflicting_sources',
      }
    return {
      answer: 'The fictional checklist records a task title and owner. [S1]',
      citations,
      draft: true,
      generated: true,
      status: 'answered',
    }
  },
}
const procedureHeadings = [
  'Overview and Role',
  'Authority',
  'Audit and Review Types',
  'Objective: What the Auditor Looks For',
  'Sampling Process',
  'Tools and Instruments',
  'Procedure Steps',
  'Submission and Reporting',
  'Feedback',
  'Training',
  'References',
]
export function makeDraft(
  template_id: keyof typeof templates,
  title: string,
  division: Draft['division'],
  request: string,
): Draft {
  const headings =
    template_id === 'procedure'
      ? procedureHeadings
      : [
          'Task and Purpose',
          'Start Date and Notice',
          'Sampling Parameters',
          'Staff Notice',
          'Tools and Instruments',
          'Submission and Reporting',
          'References',
        ]
  const sections = headings.map((heading, i) => ({
    id: `section-${i}`,
    heading,
    text:
      i === 0
        ? `Synthetic task description: ${request}\n[Owner: input required]`
        : 'Not provided: input required from the agency',
    sources: i === 0 ? [{ ...source }] : [],
  }))
  return {
    document_id: crypto.randomUUID(),
    title,
    division,
    template_id,
    status: 'Draft',
    updated_at: new Date().toISOString(),
    sections,
    flags: sections.map((section, i) => ({
      id: `flag-${i}`,
      section_id: section.id,
      type: 'Missing information',
      message:
        i === 0
          ? 'Confirm the task and assign an owner.'
          : `${section.heading}: input required from the agency.`,
      resolved: false,
    })),
  }
}
export const initialDrafts = () => [
  makeDraft(
    'procedure',
    'Demonstration review procedure',
    'PE',
    'Prepare a fictional procedure for training.',
  ),
  makeDraft(
    'kickoff',
    'Demonstration kickoff package',
    'IA',
    'Arrange a fictional review kickoff.',
  ),
]

// Local demo interfaces.
export function createDocumentService(
  read: () => Draft[],
  write: (drafts: Draft[]) => void,
) {
  const update = async (id: string, change: (draft: Draft) => Draft) => {
    await delay()
    write(
      read().map((d) =>
        d.document_id === id
          ? { ...change(d), updated_at: new Date().toISOString() }
          : d,
      ),
    )
  }
  return {
    async list() {
      await delay()
      return read()
    },
    async load(id: string) {
      await delay()
      return read().find((d) => d.document_id === id)
    },
    async create(
      template: keyof typeof templates,
      title: string,
      division: Draft['division'],
      request: string,
    ) {
      await delay()
      const draft = makeDraft(template, title, division, request)
      write([...read(), draft])
      return draft
    },
    updateSection: (id: string, sectionId: string, text: string) =>
      update(id, (d) => ({
        ...d,
        status: 'Draft',
        sections: d.sections.map((s) =>
          s.id === sectionId ? { ...s, text, edited: true } : s,
        ),
        flags: [
          ...d.flags.filter((f) => f.id !== `edit-${sectionId}`),
          {
            id: `edit-${sectionId}`,
            section_id: sectionId,
            type: 'Edited content',
            message:
              'Edited content requires agency review; original source provenance retained.',
            resolved: false,
          },
        ],
      })),
    updateStatus: (id: string) =>
      update(id, (d) => ({ ...d, status: 'In review' })),
    resolveFlag: (id: string, flagId: string, resolved: boolean) =>
      update(id, (d) => ({
        ...d,
        flags: d.flags.map((f) => (f.id === flagId ? { ...f, resolved } : f)),
      })),
  }
}
