import { auth } from './auth'
import { SessionExpired } from './api'

export type ReviewStatus = 'draft' | 'reviewed' | 'final'
export type Intake = {
  division: string
  process: string
  description: string
  program?: string
  location?: string
  period?: string
  role?: string
}
export type Detail = { name: string; value: string; origin: string }
export type Brief = Intake & {
  summary: string
  process_title: string
  details: Detail[]
  answers: Answer[]
}
export type Answer = { question: string; answer: string }
export type Question = {
  id: string
  text: string
  field: string
  why: string
  choices: string[]
}
export type Catalog = {
  divisions: {
    code: string
    label: string
    processes: { id: string; title: string }[]
  }[]
  description: { min: number; max: number }
  fields: { id: string; label: string }[]
}
export type TurnResult =
  | {
      status: 'questions'
      round: number
      questions: Question[]
      summary: string
    }
  | { status: 'ready'; brief: Brief }
export type RunSummary = {
  run_id: string
  title: string
  division?: string
  process?: string
  review_status: ReviewStatus
  current_version: number
  updated: string
}
export type Requirement = {
  citation: string
  pinpoint: string
  text: string
  quote: string
  note?: string
}
export type Step = {
  id?: string
  title: string
  actor: string
  timing: string
  action: string
  origin?: 'manual' | 'law' | 'staff'
  law_only?: boolean
  edited?: boolean
  label?: string
  source?: string
  quote?: string
  required_by?: Requirement[]
  forms?: { name: string; completed_by: string }[]
}
export type Form = {
  name: string
  completed_by: string
  note?: string
  steps: number[]
  known: string[]
  status: string
}
export type Gap = { text: string; why: string; kind?: string }
export type Runbook = {
  title: string
  notice: string
  purpose: string
  details: Detail[]
  prerequisites: string[]
  steps: Step[]
  forms: Form[]
  unsettled: Gap[]
  references: {
    laws: { citation: string; edition?: string; kind?: string; url?: string }[]
    basis: string
  }
}
export type Version = {
  version: number
  saved: string
  saved_by: string
  review_status: ReviewStatus
  changes: string[]
  note: string
}
export type RunView = {
  run_id: string
  version: number
  current_version: number
  review_status: ReviewStatus
  runbook: Runbook
  download_url: string
  saved: string
  saved_by: string
  editable: {
    locked: boolean
    purpose: boolean
    prerequisites: boolean
    unsettled: boolean
    steps: {
      manual: string[]
      staff: string[]
      law: string[]
      requirement: string[]
      add: boolean
      remove: string
      reorder: boolean
    }
    forms: string[]
    limits: Record<string, number>
  }
}
export type RunStatus =
  | { status: 'running' }
  | { status: 'failed'; error: ApiIssue }
  | ({ status: 'done' } & RunView)
type ApiIssue = { code?: string; message: string; field?: string }
type Routes = {
  form: Catalog
  turn: TurnResult
  draft: { run_id: string }
  status: RunStatus
  list: { runbooks: RunSummary[] }
  get: RunView
  save: RunView
  history: { versions: Version[] }
}

export class RunbookError extends Error {
  readonly status: number
  readonly field?: string
  constructor(status: number, issue: ApiIssue) {
    super(issue.message)
    this.status = status
    this.field = issue.field
  }
}

const baseUrl = (
  import.meta.env.VITE_RUNBOOK_API_URL ||
  'http://localhost:8766'
).replace(/\/$/, '')

export async function runbookRequest<Route extends keyof Routes>(
  route: Route,
  body: object,
  signal: AbortSignal,
): Promise<Routes[Route]> {
  const requestSignal = AbortSignal.any([signal, AbortSignal.timeout(35000)])
  async function call(refresh = false) {
    let token: string
    try {
      token = await auth.token(refresh)
    } catch (cause) {
      throw new SessionExpired('Please sign in again.', { cause })
    }
    return fetch(`${baseUrl}/runbook/${route}`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      signal: requestSignal,
      body: JSON.stringify(body),
    })
  }
  let response = await call()
  if (response.status === 401) response = await call(true)
  if (response.status === 401)
    throw new SessionExpired('Your session expired. Please sign in again.')
  const result = await response.json().catch(() => null)
  if (!response.ok) {
    const fallback =
      response.status === 429
        ? 'The runbook service is busy. Try again later.'
        : 'The runbook request failed. Try again.'
    throw new RunbookError(
      response.status,
      result?.error?.message ? result.error : { message: fallback },
    )
  }
  if (!result || typeof result !== 'object')
    throw new Error('The runbook service returned an invalid response.')
  return result
}
