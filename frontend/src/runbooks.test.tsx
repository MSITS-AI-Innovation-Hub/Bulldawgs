import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { act } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import axe from 'axe-core'
import { Application } from './App'
import { RunbookError } from './runbook-api'

const { request } = vi.hoisted(() => ({ request: vi.fn() }))
vi.mock('./runbook-api', async (original) => ({
  ...(await original<typeof import('./runbook-api')>()),
  runbookRequest: request,
}))
vi.mock('./auth', () => ({
  demoMode: false,
  auth: { restore: async () => true, logout: async () => {} },
}))

const runId = '20261122T180000-abcdef'
beforeEach(() => vi.resetAllMocks())

vi.mock('./chat-history', async (original) => ({
  ...(await original<typeof import('./chat-history')>()),
  historyRequest: async () => ({ chats: [], cursor: null }),
}))

async function checkAccessibility() {
  expect((await axe.run(document.body, {
    rules: { 'color-contrast': { enabled: false } },
  })).violations).toEqual([])
}
const draft = {
  run_id: runId,
  version: 1,
  current_version: 1,
  review_status: 'draft',
  saved: '2026-11-22T18:00:00Z',
  runbook: {
    title: 'Synthetic review',
    notice: 'Draft: advisory only',
    purpose: 'A fictional review.',
    details: [],
    prerequisites: [],
    forms: [],
    unsettled: [],
    steps: [
      {
        id: 's1',
        title: 'Record sample',
        actor: 'Reviewer',
        timing: 'After intake',
        action: 'Record the sample.',
        law_only: true,
        origin: 'law',
        required_by: [],
      },
    ],
    references: { laws: [], basis: 'Synthetic manual' },
  },
  editable: {
    locked: false,
    purpose: true,
    prerequisites: true,
    unsettled: true,
    forms: [],
    steps: {
      manual: [],
      law: ['actor', 'timing'],
      staff: [],
      requirement: ['note'],
      add: true,
      remove: 'manual and staff steps',
      reorder: true,
    },
    limits: {
      title: 100,
      actor: 120,
      timing: 160,
      action: 1500,
      purpose: 1200,
      prerequisites: 20,
      steps: 40,
      gaps: 20,
    },
  },
}

const summary = {
  ...draft,
  title: draft.runbook.title,
  updated: draft.saved,
  division: 'PE',
  process: 'pe_sample',
}
const catalog = {
  divisions: [{
    code: 'PE',
    label: 'Program Evaluation',
    processes: [{ id: 'pe_sample', title: 'Sample review' }],
  }],
  fields: [],
  description: { min: 20, max: 4000 },
}

function openDocuments(path = '/documents') {
  render(
    <RouterProvider
      router={createMemoryRouter([{ path: '*', element: <Application /> }], {
        initialEntries: [path],
      })}
    />,
  )
  return userEvent.setup()
}

it('confirms clarifications, resumes the same run, and opens the generated version', async () => {
  let checks = 0
  let ready = false
  const intake = {
    division: 'PE',
    process: '',
    description: 'A fictional review covering a sample of records.',
  }
  request.mockImplementation(async (route, payload) => {
    if (route === 'list') return { runbooks: ready ? [summary] : [] }
    if (route === 'form') return catalog
    if (route === 'turn')
      return payload.round === 1
        ? {
            status: 'questions',
            round: 1,
            questions: [{ id: 'period', text: 'Review period?', choices: [] }],
          }
        : {
            status: 'ready',
            brief: {
              ...intake,
              summary: 'A fictional review.',
              process_title: 'Sample review',
              details: [],
              answers: payload.answers,
            },
          }
    if (route === 'draft') return { run_id: runId }
    if (route === 'status') {
      if (++checks === 1) return { status: 'running' }
      if (checks === 2) throw new Error('Connection interrupted.')
      ready = true
      return { ...draft, status: 'done' }
    }
    throw new Error('Unexpected route')
  })
  const user = openDocuments()
  await user.click(await screen.findByRole('button', { name: 'New runbook' }))
  await user.selectOptions(await screen.findByLabelText('Division'), 'PE')
  await checkAccessibility()
  await user.type(screen.getByLabelText('Task description'), intake.description)
  await user.click(screen.getByRole('button', { name: 'Continue' }))
  await user.type(await screen.findByLabelText('Review period?'), 'September')
  await user.click(screen.getByRole('button', { name: 'Continue' }))
  await screen.findByRole('heading', { name: 'Confirm brief' })
  expect(request).toHaveBeenCalledWith(
    'turn',
    {
      ...intake,
      round: 2,
      answers: [{ question: 'Review period?', answer: 'September' }],
    },
    expect.anything(),
  )
  expect(
    request.mock.calls.filter(([route]) => route === 'draft'),
  ).toHaveLength(0)
  await user.click(screen.getByRole('button', { name: 'Generate draft' }))
  await screen.findByRole('heading', { name: 'Runbook generation' })
  const firstStatus = request.mock.calls.find(([route]) => route === 'status')
  await user.click(screen.getByRole('link', { name: 'Chat' }))
  expect(firstStatus?.[2].aborted).toBe(true)
  await user.click(screen.getByRole('link', { name: 'Documents' }))
  expect(screen.getByRole('button', { name: 'New runbook' })).toBeDisabled()
  await checkAccessibility()
  await user.click(screen.getByRole('button', { name: 'Resume generation' }))
  await user.click(
    await screen.findByRole('button', { name: 'Resume status check' }),
  )
  await screen.findByRole('heading', { name: 'Synthetic review' })
  await user.click(screen.getByRole('button', { name: 'Back to library' }))
  expect(await screen.findByRole('cell', { name: 'Program Evaluation' })).toBeVisible()
  expect(screen.getByRole('cell', { name: 'Sample review' })).toBeVisible()
  expect(
    request.mock.calls.filter(([route]) => route === 'draft'),
  ).toHaveLength(1)
  expect(
    request.mock.calls.filter(
      ([route, body]) => route === 'status' && body.run_id === runId,
    ),
  ).toHaveLength(3)
})

it('keeps unsaved edits after a version conflict and locks the legal step text', async () => {
  request.mockImplementation(async (route) => {
    if (route === 'list')
      return {
        runbooks: [
          { ...draft, title: draft.runbook.title, updated: draft.saved },
        ],
      }
    if (route === 'get') return draft
    if (route === 'save')
      throw new RunbookError(409, { message: 'A newer version exists.' })
    throw new Error('Unexpected route')
  })
  const user = openDocuments()
  await user.click(
    await screen.findByRole('button', { name: 'Synthetic review' }),
  )
  await user.click(await screen.findByRole('button', { name: 'Edit runbook' }))
  expect(screen.getByRole('heading', { name: 'Edit runbook' })).toHaveFocus()
  await checkAccessibility()
  const step = screen.getByRole('group', { name: /Step 1/ })
  expect(within(step).getByLabelText('Action')).toHaveAttribute('readonly')
  expect(
    within(step).queryByRole('button', { name: /Remove step/ }),
  ).not.toBeInTheDocument()
  await user.type(screen.getByLabelText('Purpose'), ' Updated.')
  await user.click(screen.getByRole('button', { name: 'Save new version' }))
  await screen.findByRole('button', { name: 'Reload latest version' })
  await checkAccessibility()
  expect(screen.getByLabelText('Purpose')).toHaveValue(
    'A fictional review. Updated.',
  )
  expect(request).toHaveBeenCalledWith(
    'save',
    expect.objectContaining({
      run_id: runId,
      base_version: 1,
      runbook: expect.objectContaining({
        purpose: 'A fictional review. Updated.',
      }),
    }),
    expect.anything(),
  )
})

it.each([false, true])('resumes a generation URL and releases the slot when the run ends (missing: %s)', async (missing) => {
  request.mockImplementation(async (route) => {
    if (route === 'list') return { runbooks: [] }
    if (route === 'status') {
      if (missing) throw new RunbookError(404, { message: 'Run unavailable.' })
      return { status: 'failed', error: { message: 'Generation failed.' } }
    }
    throw new Error('Unexpected route')
  })
  const user = openDocuments(`/documents?run=${runId}`)
  expect(await screen.findByRole('alert')).toHaveTextContent(
    missing ? 'Run unavailable.' : 'Generation failed.',
  )
  await user.click(screen.getByRole('button', { name: 'Back to library' }))
  expect(screen.getByRole('button', { name: 'New runbook' })).toBeEnabled()
  expect(screen.queryByRole('button', { name: 'Resume generation' })).toBeNull()
  expect(request.mock.calls.map(([route]) => route)).not.toContain('draft')
})

it('polls every four seconds and stops polling on sign-out', async () => {
  vi.useFakeTimers()
  try {
    request.mockImplementation(async (route) =>
      route === 'list' ? { runbooks: [] } : { status: 'running' },
    )
    const statusCalls = () => request.mock.calls.filter(([route]) => route === 'status')
    await act(async () => {
      openDocuments(`/documents?run=${runId}`)
    })
    expect(statusCalls()).toHaveLength(1)
    await act(() => vi.advanceTimersByTimeAsync(3999))
    expect(statusCalls()).toHaveLength(1)
    await act(() => vi.advanceTimersByTimeAsync(1))
    expect(statusCalls()).toHaveLength(2)
    await act(async () => screen.getByRole('button', { name: 'Sign out' }).click())
    expect(statusCalls()[1][2].aborted).toBe(true)
    await act(() => vi.advanceTimersByTimeAsync(4000))
    expect(statusCalls()).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeVisible()
  } finally {
    vi.useRealTimers()
  }
})

it.each([true, false])('handles unknown and missing metadata (catalog available: %s)', async (available) => {
  request.mockImplementation(async (route) => {
    if (route === 'list') return {
      runbooks: [
        { ...summary, division: 'OTHER', process: 'other_process' },
        { ...summary, run_id: 'old-run', division: undefined, process: undefined },
      ],
    }
    if (route === 'form' && available) return catalog
    throw new Error('Catalog unavailable')
  })
  openDocuments()
  expect(await screen.findByRole('cell', { name: 'OTHER' })).toBeVisible()
  expect(screen.getByRole('cell', { name: 'other_process' })).toBeVisible()
  expect(screen.getAllByRole('cell', { name: 'Not specified' })).toHaveLength(2)
  const tableRegion = screen.getByRole('region', { name: 'Saved runbooks' })
  expect(tableRegion).toHaveAttribute('tabindex', '0')
  tableRegion.focus()
  expect(tableRegion).toHaveFocus()
})

it('keeps division and process labels after saving a version', async () => {
  request.mockImplementation(async (route) => {
    if (route === 'list') return { runbooks: [summary] }
    if (route === 'form') return catalog
    if (route === 'get') return draft
    if (route === 'save') return { ...draft, version: 2, current_version: 2, review_status: 'reviewed' }
    throw new Error('Unexpected route')
  })
  const user = openDocuments()
  await user.click(await screen.findByRole('button', { name: 'Synthetic review' }))
  await user.selectOptions(await screen.findByLabelText('Review status'), 'reviewed')
  await user.click(screen.getByRole('button', { name: 'Update status' }))
  await screen.findByText('Saved version 2.')
  await user.click(screen.getByRole('button', { name: 'Back to library' }))
  expect(await screen.findByRole('cell', { name: 'Program Evaluation' })).toBeVisible()
  expect(screen.getByRole('cell', { name: 'Sample review' })).toBeVisible()
  expect(screen.getByRole('cell', { name: '2' })).toBeVisible()
})

it('saves a review status only with its button and confirms Final', async () => {
  request.mockImplementation(async (route, payload) => {
    if (route === 'list') return { runbooks: [summary] }
    if (route === 'form') return catalog
    if (route === 'get') return draft
    if (route === 'save') return { ...draft, version: 2, current_version: 2, review_status: payload.review_status }
    throw new Error('Unexpected route')
  })
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
  const user = openDocuments()
  await user.click(await screen.findByRole('button', { name: 'Synthetic review' }))
  expect(screen.getByRole('status')).toBeEmptyDOMElement()
  await user.selectOptions(await screen.findByLabelText('Review status'), 'reviewed')
  await user.selectOptions(screen.getByLabelText('Review status'), 'final')
  expect(request).not.toHaveBeenCalledWith('save', expect.anything(), expect.anything())
  await user.click(screen.getByRole('button', { name: 'Update status' }))
  expect(confirm).toHaveBeenCalled()
  expect(request).not.toHaveBeenCalledWith('save', expect.anything(), expect.anything())
  confirm.mockReturnValue(true)
  await user.click(screen.getByRole('button', { name: 'Update status' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Saved version 2.')
  expect(request).toHaveBeenCalledWith('save', expect.objectContaining({ review_status: 'final' }), expect.anything())
})

it('offers follow-up choices as radio buttons with a free answer', async () => {
  request.mockImplementation(async (route, payload) => {
    if (route === 'list') return { runbooks: [] }
    if (route === 'form') return catalog
    if (route === 'turn')
      return payload.round === 1
        ? { status: 'questions', round: 1, questions: [{ id: 'law', text: 'Does the law apply?', field: 'law', why: 'x', choices: ['Yes', 'No', 'Not sure'] }] }
        : { status: 'ready', brief: { division: 'PE', process: '', description: 'x', summary: 'A fictional review.', process_title: 'Sample', details: [], answers: payload.answers } }
    throw new Error('Unexpected route')
  })
  const user = openDocuments()
  await user.click(await screen.findByRole('button', { name: 'New runbook' }))
  await user.selectOptions(await screen.findByLabelText('Division'), 'PE')
  await user.type(screen.getByLabelText('Task description'), 'A fictional review covering a sample of records.')
  await user.click(screen.getByRole('button', { name: 'Continue' }))
  const group = await screen.findByRole('group', { name: 'Does the law apply?' })
  expect(within(group).getAllByRole('radio')).toHaveLength(3)
  expect(document.querySelector('datalist')).toBeNull()
  const result = await axe.run(document.body, { rules: { 'color-contrast': { enabled: false } } })
  expect(result.violations.map((violation) => violation.id)).toEqual([])
  await user.click(within(group).getByRole('radio', { name: 'No' }))
  await user.click(screen.getByRole('button', { name: 'Continue' }))
  await screen.findByText('Confirm brief')
  expect(request).toHaveBeenCalledWith('turn', expect.objectContaining({
    round: 2, answers: [{ question: 'Does the law apply?', answer: 'No' }],
  }), expect.anything())
})

it('moves focus to the next item when one is removed in the editor', async () => {
  const twoPrerequisites = { ...draft, runbook: { ...draft.runbook, prerequisites: ['First fictional item', 'Second fictional item'] } }
  request.mockImplementation(async (route) => {
    if (route === 'list') return { runbooks: [summary] }
    if (route === 'form') return catalog
    if (route === 'get') return twoPrerequisites
    throw new Error('Unexpected route')
  })
  const user = openDocuments()
  await user.click(await screen.findByRole('button', { name: 'Synthetic review' }))
  await user.click(await screen.findByRole('button', { name: 'Edit runbook' }))
  await user.click(await screen.findByRole('button', { name: 'Remove prerequisite 1' }))
  await waitFor(() => expect(screen.getByLabelText('Prerequisite 1')).toHaveFocus())
  expect(screen.getByLabelText('Prerequisite 1')).toHaveValue('Second fictional item')
  await user.click(screen.getByRole('button', { name: 'Remove prerequisite 1' }))
  await waitFor(() => expect(screen.getByRole('heading', { name: 'Prerequisites' })).toHaveFocus())
  await user.click(screen.getByRole('button', { name: 'Add prerequisite' }))
  await waitFor(() => expect(screen.getByLabelText('Prerequisite 1')).toHaveFocus())
  const result = await axe.run(document.body, { rules: { 'color-contrast': { enabled: false } } })
  expect(result.violations.map((violation) => violation.id)).toEqual([])
})

it('marks and focuses the intake field the API rejected', async () => {
  request.mockImplementation(async (route) => {
    if (route === 'list') return { runbooks: [] }
    if (route === 'form') return catalog
    if (route === 'turn')
      throw new RunbookError(400, { message: 'Describe the task in 20 to 4000 characters.', field: 'description' })
    throw new Error('Unexpected route')
  })
  const user = openDocuments()
  await user.click(await screen.findByRole('button', { name: 'New runbook' }))
  await user.selectOptions(await screen.findByLabelText('Division'), 'PE')
  await user.type(screen.getByLabelText('Task description'), 'A fictional review covering a sample of records.')
  await user.click(screen.getByRole('button', { name: 'Continue' }))
  const description = screen.getByLabelText('Task description')
  await waitFor(() => expect(description).toHaveFocus())
  expect(description).toHaveAttribute('aria-invalid', 'true')
  expect(description).toHaveAccessibleDescription('Describe the task in 20 to 4000 characters.')
  expect(screen.getByLabelText('Division')).not.toHaveAttribute('aria-invalid')
})
