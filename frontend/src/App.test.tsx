vi.mock('./auth', () => ({
  demoMode: true,
  auth: {
    restore: async () => false,
    logout: async () => {},
    login: async (username: string, password: string) => {
      if (username !== 'demo' || password !== 'Demo-only-2026!')
        throw new Error('Incorrect demo credentials.')
      return 'DONE'
    },
  },
  authMessage: (error: Error) => error.message,
}))
import { act, render, screen, within, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import axe from 'axe-core'
import { Application } from './App'
import { startTranscription } from './transcribe'

vi.mock('./transcribe', () => ({ startTranscription: vi.fn() }))
beforeEach(() => {
  vi.mocked(startTranscription).mockReset()
})
import { demoCredentials, chatService, source } from './mock'

function start(path = '/sign-in') {
  const router = createMemoryRouter([{ path: '*', element: <Application /> }], {
    initialEntries: [path],
  })
  render(<RouterProvider router={router} />)
  return { user: userEvent.setup(), router }
}
async function login(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByLabelText('Username')
  await user.type(screen.getByLabelText('Username'), demoCredentials.username)
  await user.type(screen.getByLabelText('Password'), demoCredentials.password)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  await screen.findByRole('heading', { name: 'Chat', level: 1 })
}
describe('local workspace', () => {
  it('redirects protected routes, reports bad credentials, and signs out', async () => {
    const { user, router } = start('/documents')
    await screen.findByLabelText('Username')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Both fields are required',
    )
    await login(user)
    expect(document.title).toContain('Chat')
    expect(screen.queryByRole('contentinfo')).not.toBeInTheDocument()
    expect(screen.queryByText('Draft: advisory only')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(router.state.location.pathname).toBe('/sign-in')
    expect(screen.getByLabelText('Password')).toHaveValue('')
  })
  it('validates chat, answers once across all divisions, and preserves independent history across pages', async () => {
    const { user } = start()
    await login(user)
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect(screen.getByRole('alert')).toHaveTextContent('1,000')
    expect(screen.queryByLabelText('Response mode')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Division')).not.toBeInTheDocument()
    await user.click(screen.getByText('Demo examples'))
    await user.click(
      within(screen.getByRole('complementary', { name: 'Conversations' }))
        .getByRole('button', { name: 'Summarize the synthetic checklist' }),
    )
    await user.keyboard('{Enter}')
    await screen.findByText(/The fictional checklist records a task title and owner/)
    expect(within(screen.getByRole('log')).getByText('Draft: advisory only')).toBeVisible()
    expect(screen.queryByText(/s3:\/\//)).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /s3:/ })).not.toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    await user.click(screen.getByRole('link', { name: 'Chat' }))
    expect(screen.getByRole('log').querySelectorAll('article')).toHaveLength(1)
  })
  it('shows conflicts and retains failed questions for retry', async () => {
    const { user } = start()
    await login(user)
    await user.click(screen.getByText('Demo examples'))
    await user.click(
      screen.getByRole('button', {
        name: 'Compare the conflicting synthetic copies',
      }),
    )
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    await screen.findByText(/conflicting sources/)
    await user.click(
      screen.getByRole('button', { name: 'Simulate a service failure' }),
    )
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    await screen.findByRole('button', { name: 'Retry question 2' })
    expect(screen.getByLabelText('Your question')).toHaveValue(
      'Simulate a service failure',
    )
  })
  it('edits, cancels, warns on navigation, resolves flags, and marks a draft In review', async () => {
    const { user } = start()
    await login(user)
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    await user.click(
      screen.getByRole('button', { name: 'Edit Overview and Role' }),
    )
    await user.clear(screen.getByLabelText('Edit Overview and Role'))
    await user.type(
      screen.getByLabelText('Edit Overview and Role'),
      'Synthetic revised text',
    )
    expect(
      screen.getByRole('button', { name: 'Export to Word' }),
    ).toBeDisabled()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    await user.click(screen.getByRole('link', { name: 'Chat' }))
    expect(confirm).toHaveBeenCalled()
    expect(screen.getByLabelText('Edit Overview and Role')).toHaveValue(
      'Synthetic revised text',
    )
    await user.click(screen.getByRole('button', { name: 'Save section' }))
    await screen.findByText('Edited — review required')
    expect(screen.getByText('Synthetic revised text')).toBeInTheDocument()
    const flags = within(screen.getByRole('complementary'))
    await user.click(flags.getAllByRole('button', { name: /^Resolve:/ })[0])
    expect(await flags.findByText('Resolved')).toBeVisible()
    expect(flags.getByRole('button', { name: /^Reopen:/ })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Mark In review' }))
    await screen.findByText('Draft marked In review. This is not approval.')
    expect(
      screen.getByRole('button', { name: 'Mark In review' }),
    ).toBeDisabled()
    await user.click(
      screen.getByRole('button', { name: 'Edit Overview and Role' }),
    )
    await user.click(screen.getByRole('button', { name: 'Cancel editing' }))
    expect(
      screen.queryByRole('textbox', { name: 'Edit Overview and Role' }),
    ).not.toBeInTheDocument()
  })
  it('creates a synthetic document and resets it on sign-out', async () => {
    const { user } = start()
    await login(user)
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    await user.click(screen.getByRole('button', { name: 'New document' }))
    await user.selectOptions(screen.getByLabelText('Template'), 'kickoff')
    await user.type(
      screen.getByLabelText('Document title'),
      'Fictional training task',
    )
    await user.type(
      screen.getByLabelText('Describe the task'),
      'Schedule a fictional training review',
    )
    await user.click(screen.getByRole('button', { name: 'Create draft' }))
    await screen.findByRole('heading', { name: 'Fictional training task' })
    expect(
      screen.getByRole('heading', { name: 'Start Date and Notice' }),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    await login(user)
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    expect(
      screen.queryByText('Fictional training task'),
    ).not.toBeInTheDocument()
  })
  it('has no automated semantic accessibility violations on the app pages', async () => {
    const { user, router } = start()
    const check = async () =>
      expect(
        (
          await axe.run(document.body, {
            rules: { 'color-contrast': { enabled: false } },
          })
        ).violations,
      ).toEqual([])
    await check()
    await login(user)
    await check()
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    await check()
    await act(() => router.navigate('/design-system'))
    await check()
  })

  it('protects the design system route and previews a local form submission', async () => {
    const { user, router } = start('/design-system')
    await screen.findByRole('heading', { name: 'Sign in', level: 1 })
    expect(router.state.location.pathname).toBe('/sign-in')
    await login(user)
    expect(screen.queryByRole('link', { name: 'Design system' })).not.toBeInTheDocument()
    await act(() => router.navigate('/design-system'))
    expect(screen.getByRole('heading', { name: 'Design system', level: 1 })).toBeVisible()
    expect(document.title).toContain('Design system')
    expect(screen.getByLabelText('Focused')).toHaveAttribute('data-focus-preview')
    expect(screen.getByLabelText('Error')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Error')).toHaveAccessibleDescription('Enter a runbook name.')
    expect(screen.getByRole('button', { name: 'Unavailable' })).toBeDisabled()
    for (const status of ['Draft', 'Reviewed', 'Final']) {
      expect(screen.getByText(status)).toHaveClass(`ui-badge--${status.toLowerCase()}`)
    }
    const name = screen.getByLabelText('Runbook name')
    await user.type(name, 'Example runbook')
    await user.click(screen.getByRole('button', { name: 'Preview submission' }))
    expect(screen.getByRole('status')).toHaveTextContent('Sample form submitted locally.')
    await user.click(screen.getByRole('button', { name: 'Reset' }))
    expect(name).toHaveValue('')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })
  it('enforces the question boundary and keeps Shift+Enter as a newline', async () => {
    const { user } = start()
    await login(user)
    const question = screen.getByLabelText('Your question')
    await user.click(question)
    await user.paste('x'.repeat(1001))
    await user.keyboard('{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('1,000')
    expect(screen.getByRole('log').querySelectorAll('article')).toHaveLength(0)
    await user.clear(question)
    await user.type(question, 'Fictional task')
    await user.keyboard('{Shift>}{Enter}{/Shift}')
    expect(question).toHaveValue('Fictional task\n')
    await user.keyboard('{Enter}')
    await screen.findByText(/insufficient evidence/)
  })
  it('adds an AWS transcript to the draft and waits for an explicit send', async () => {
    const stop = vi.fn()
    const transport = vi.mocked(startTranscription)
    transport.mockImplementation((_signal, events) => {
      events.listening()
      stop.mockImplementation(events.finishing)
      return { stop }
    })
    const { user } = start()
    await login(user)
    const question = screen.getByLabelText('Your question')
    await user.type(question, 'Review')
    await user.click(screen.getByRole('button', { name: 'Start voice dictation' }))
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Stop voice dictation' }))
    expect(stop).toHaveBeenCalledOnce()
    act(() => transport.mock.calls[0][1].complete('a fictional task'))
    expect(question).toHaveValue('Review a fictional task')
    expect(screen.getByRole('log').querySelectorAll('article')).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await within(screen.getByRole('log')).findByText('Review a fictional task')).toBeVisible()
    await screen.findByText(/insufficient evidence/)
    await user.click(screen.getByRole('button', { name: 'Start voice dictation' }))
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    expect(transport.mock.calls[1][0].aborted).toBe(true)
  })

  it('keeps a typed draft after cancelling or failing to connect to AWS dictation', async () => {
    const transport = vi.mocked(startTranscription)
    transport.mockReturnValue({ stop: vi.fn() })
    const { user } = start()
    await login(user)
    const question = screen.getByLabelText('Your question')
    await user.type(question, 'A typed question')
    await user.click(screen.getByRole('button', { name: 'Start voice dictation' }))
    await user.click(screen.getByRole('button', { name: 'Cancel voice dictation' }))
    expect(transport.mock.calls[0][0].aborted).toBe(true)
    act(() => transport.mock.calls[0][1].complete('stale transcript'))
    await user.click(screen.getByRole('button', { name: 'Start voice dictation' }))
    act(() => transport.mock.calls[1][1].failed('AWS dictation is unavailable.'))
    expect(screen.getByText('AWS dictation is unavailable.')).toBeVisible()
    expect(question).toHaveValue('A typed question')
    expect(screen.getByRole('button', { name: 'Send message' })).toBeEnabled()
  })
  it('keeps separate conversation threads and completes a pending reply across navigation', async () => {
    const { user } = start()
    await login(user)
    await user.type(
      screen.getByLabelText('Your question'),
      'First fictional question',
    )
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect(
      within(screen.getByRole('log')).getByText('First fictional question'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    await user.click(screen.getByRole('link', { name: 'Chat' }))
    await screen.findByText(/insufficient evidence/)
    await user.type(
      screen.getByLabelText('Your question'),
      'Second fictional question',
    )
    await user.keyboard('{Enter}')
    await screen.findAllByText(/insufficient evidence/)
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: 'Send message' }),
      ).toBeEnabled(),
    )
    expect(screen.getByRole('log').querySelectorAll('article')).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: 'New chat' }))
    expect(screen.getByRole('log').querySelectorAll('article')).toHaveLength(0)
    await user.type(
      screen.getByLabelText('Your question'),
      'Separate fictional question',
    )
    await user.keyboard('{Enter}')
    await screen.findByText(/insufficient evidence/)
    await user.click(
      within(
        screen.getByRole('navigation', { name: 'Chat history' }),
      ).getByRole('button', { name: 'First fictional question' }),
    )
    expect(screen.getByRole('log').querySelectorAll('article')).toHaveLength(2)
    expect(
      within(screen.getByRole('log')).queryByText(
        'Separate fictional question',
      ),
    ).not.toBeInTheDocument()
  })
  it('moves keyboard focus from a flag to its section and can reopen a resolved flag', async () => {
    const { user } = start()
    await login(user)
    await user.click(screen.getByRole('link', { name: 'Documents' }))
    const flags = within(screen.getByRole('complementary'))
    await user.click(
      flags.getByRole('link', {
        name: 'Confirm the task and assign an owner.',
      }),
    )
    expect(
      screen.getByRole('heading', { name: 'Overview and Role' }),
    ).toHaveFocus()
    await user.click(
      flags.getByRole('button', {
        name: 'Resolve: Confirm the task and assign an owner.',
      }),
    )
    const reopen = await screen.findByRole('button', {
      name: 'Reopen: Confirm the task and assign an owner.',
    })
    await user.click(reopen)
    await screen.findByRole('button', {
      name: 'Resolve: Confirm the task and assign an owner.',
    })
    expect(screen.getByRole('button', { name: 'Mark In review' })).toBeEnabled()
  })
})


it('shows a low-relevance notice without hiding the answer or blocking citation controls', async () => {
  vi.spyOn(chatService, 'send').mockResolvedValue({
    answer: 'The synthetic answer remains available. [S1]', citations: [source],
    generated: true, draft: true, status: 'answered',
    warnings: [{ code: 'LOW_RELEVANCE', message: 'This answer may not fully address your question. Check the cited passages or ask a more specific follow-up.' }],
  })
  const { user } = start()
  await login(user)
  await user.type(screen.getByLabelText('Your question'), 'Synthetic task')
  await user.click(screen.getByRole('button', { name: 'Send message' }))
  await screen.findByText('Check against the sources')
  expect(screen.getByText(/The synthetic answer remains available/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Retry question 1' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: /^\[1\] Source 1:/ }))
  expect(screen.getByText(source.excerpt)).toBeVisible()
})

describe('screen-reader behaviour of the chat', () => {
  it('keeps the question box focusable while waiting and announces the answer once', async () => {
    let reply: (value: Awaited<ReturnType<typeof chatService.send>>) => void = () => {}
    vi.spyOn(chatService, 'send').mockImplementation(() => new Promise((resolve) => { reply = resolve }))
    const { user } = start()
    await login(user)
    const question = screen.getByLabelText('Your question')
    await user.type(question, 'Synthetic task{Enter}')
    expect(question).not.toBeDisabled()
    expect(question).toHaveAttribute('aria-disabled', 'true')
    expect(question).toHaveFocus()
    const log = screen.getByRole('log')
    expect(log).toHaveAttribute('aria-live', 'off')
    expect(within(log).queryByRole('status')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByText('Searching…', { selector: '.sr-only' })).toBeInTheDocument())
    await act(async () => reply({
      answer: 'The synthetic answer. [S1]', citations: [source],
      generated: true, draft: true, status: 'answered',
    }))
    await waitFor(() =>
      expect(screen.getByText('Answer: The synthetic answer. 1 source.', { selector: '.sr-only' })).toBeInTheDocument())
    expect(question).toHaveFocus()
    expect(screen.getByRole('heading', { name: 'Program Integrity Assistant, answer 1' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: `[1] Source 1: ${source.label}` })).toBeInTheDocument()
  })

  it('has no automated accessibility violations with an answer and its sources open', async () => {
    vi.spyOn(chatService, 'send').mockResolvedValue({
      answer: 'The synthetic answer. [S1]', citations: [source],
      generated: true, draft: true, status: 'answered',
    })
    const { user } = start()
    await login(user)
    await user.type(screen.getByLabelText('Your question'), 'Synthetic task{Enter}')
    await user.click(await screen.findByText(/^Sources/))
    const result = await axe.run(document.body, { rules: { 'color-contrast': { enabled: false } } })
    expect(result.violations.map((violation) => violation.id)).toEqual([])
  })
})

it('shows how a follow-up was read in expandable details', async () => {
  vi.spyOn(chatService, 'send').mockResolvedValue({
    answer: 'The synthetic answer. [S1]', citations: [source],
    generated: true, draft: true, status: 'answered',
    interpreted_as: 'How long does the synthetic reviewer have to respond?',
  })
  const { user } = start()
  await login(user)
  await user.type(screen.getByLabelText('Your question'), 'And how long?{Enter}')
  const summary = await screen.findByText('How this question was read')
  const rewritten = screen.getByText('How long does the synthetic reviewer have to respond?')
  expect(rewritten).not.toBeVisible()
  await user.click(summary)
  expect(rewritten).toBeVisible()
})
