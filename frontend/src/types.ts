export const divisions = {
  all: 'All divisions',
  DIR: 'Program Integrity',
  PE: 'Program Evaluation',
  IA: 'Internal Audit',
  QA: 'Quality Assurance',
  CR: 'Compliance Review',
} as const
export type Division = keyof typeof divisions
export type ChatRequest = {
  question: string
  division: Division
  mode: 'answer' | 'evidence'
}
export type Citation = {
  id: string
  label: string
  type: 'manual' | 'authority'
  source_uri: string
  url: string | null
  excerpt: string
  quotes?: string[]
  review_notes: string
  metadata?: Record<string, string>
}
export type ChatResponse = {
  answer: string
  citations: Citation[]
  draft: true
  generated: boolean
  warnings?: { code: 'LOW_RELEVANCE'; message: string }[]
  /** Rewritten follow-up question, if any. */
  interpreted_as?: string
  status:
    | 'answered'
    | 'retrieval_only'
    | 'conflicting_sources'
    | 'insufficient_evidence'
}
export type Turn = {
  id: string
  chatId: string
  request: ChatRequest
  response?: ChatResponse
  error?: string
  unresolved?: boolean
}
export type ChatThread = {
  id: string
  title: string
  updated?: string
  deleting?: boolean
}
export type Section = {
  id: string
  heading: string
  text: string
  sources: Citation[]
  edited?: boolean
}
export type Flag = {
  id: string
  section_id: string
  type: string
  message: string
  resolved: boolean
}
export type Draft = {
  document_id: string
  title: string
  division: Exclude<Division, 'all'>
  template_id: string
  status: 'Draft' | 'In review'
  updated_at: string
  sections: Section[]
  flags: Flag[]
}
