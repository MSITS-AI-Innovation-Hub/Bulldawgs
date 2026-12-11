import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import axe from 'axe-core'
import { Application } from './App'
import { SessionExpired } from './api'

const { request, save, send } = vi.hoisted(() => ({
  request: vi.fn(),
  save: vi.fn(),
  send: vi.fn(),
}))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  sendChat: send,
}))
vi.mock('./auth', () => ({
  demoMode: false,
  auth: { restore: async () => true, logout: async () => {} },
}))
vi.mock('./chat-history', async (original) => ({
  ...(await original<typeof import('./chat-history')>()),
  historyRequest: request,
  saveTurn: save,
}))
beforeEach(() => vi.resetAllMocks())

const response = {
  answer: 'Session answer',
  generated: true,
  draft: true,
  status: 'answered',
  citations: [],
}

function openApp() {
  return render(
    <RouterProvider
      router={createMemoryRouter([{ path: '*', element: <Application /> }], {
        initialEntries: ['/chat'],
      })}
    />,
  )
}

it('reopens the saved evidence after remount and deletes the conversation', async () => {
  const chat = { id: 'chat-1', title: 'Saved fictional question' }
  let deleted = false
  request.mockImplementation(async (route) => {
    if (route === 'list') return { chats: deleted ? [] : [chat], cursor: null }
    if (route === 'delete') {
      deleted = true
      return { done: true }
    }
    return {
      turns: [
        {
          id: 'turn-1',
          chatId: chat.id,
          request: { question: chat.title, division: 'all', mode: 'evidence' },
          response: {
            answer: 'Original answer [S1]',
            generated: false,
            draft: true,
            status: 'retrieval_only',
            citations: [
              {
                id: 'S1',
                label: 'Original source',
                type: 'manual',
                url: null,
                source_uri: 's3://test/example',
                excerpt: 'Original stored excerpt',
                review_notes: 'Original review note',
              },
            ],
          },
        },
      ],
      cursor: null,
    }
  })
  const user = userEvent.setup()
  const first = openApp()
  await screen.findByRole('button', { name: chat.title }, { timeout: 5000 })
  first.unmount()
  openApp()
  await user.click(await screen.findByRole('button', { name: chat.title }, { timeout: 5000 }))
  await user.click(
    await within(screen.getByRole('log')).findByRole('button', {
      name: /^\[1\] Source 1:/,
    }),
  )
  expect(screen.getByText('Original stored excerpt')).toBeVisible()
  expect(screen.getByText('Original stored excerpt').closest('li')).toHaveFocus()
  expect(
    screen.getByText('Original review note', { exact: false }),
  ).toBeVisible()
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  await user.click(
    screen.getByRole('button', { name: 'Delete chat: ' + chat.title }),
  )
  await screen.findByText('How can I help?')
  expect(
    screen.queryByRole('button', { name: chat.title }),
  ).not.toBeInTheDocument()
  expect(save).not.toHaveBeenCalled()
})

it('preserves a typed question and offers session-only chat after a history failure', async () => {
  request.mockRejectedValue(new Error('History offline'))
  send.mockResolvedValue(response)
  const user = userEvent.setup()
  openApp()
  await screen.findByRole('button', { name: 'Continue without saving' })
  const input = screen.getByRole('textbox')
  await user.type(input, 'A fictional question')
  await user.keyboard('{Enter}')
  expect(send).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
  expect(screen.queryByRole('button', { name: 'Reload history' })).toBeNull()
  expect((await axe.run(document.body, {
    rules: { 'color-contrast': { enabled: false } },
  })).violations).toEqual([])
  await user.click(screen.getByRole('button', { name: 'Continue without saving' }))
  expect(input).toHaveFocus()
  expect(input).toHaveValue('A fictional question')
  await user.keyboard('{Enter}')
  expect(await screen.findByText('Session answer')).toBeVisible()
  expect(send).toHaveBeenCalledWith(
    { question: 'A fictional question', division: 'all', mode: 'answer' },
    expect.any(AbortSignal),
  )
  expect(request.mock.calls.map(([route]) => route)).toEqual(['list'])
  expect(save).not.toHaveBeenCalled()
})

it.each([
  /usual routine case review sample size/,
  /cannot be reached during a satisfaction call/,
  /timeliness checks performed/,
])('prefills the example matching %s and saves it only after an explicit send', async (prompt) => {
  request.mockResolvedValue({ chats: [], cursor: null })
  save.mockImplementation(async (chatId, id, question) => ({
    chatId, id, request: question, response,
  }))
  const user = userEvent.setup()
  openApp()
  const example = await screen.findByRole('button', { name: prompt })
  const input = screen.getByRole('textbox')
  expect(input.compareDocumentPosition(example) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Reload history' })).toBeNull()
  await user.click(example)
  expect(input).toHaveFocus()
  expect(input).toHaveValue(example.textContent)
  expect(example).toBeDisabled()
  expect(save).not.toHaveBeenCalled()
  await user.keyboard('{Enter}')
  expect(await screen.findByText('Session answer')).toBeVisible()
  expect(request.mock.calls.map(([route]) => route)).toEqual(['list', 'create'])
  expect(save).toHaveBeenCalledOnce()
  expect(send).not.toHaveBeenCalled()
})

it('lets keyboard users focus the history list and load more conversations', async () => {
  request.mockResolvedValueOnce({ chats: [{ id: 'first', title: 'First conversation' }], cursor: 'next' })
  request.mockResolvedValueOnce({ chats: [{ id: 'second', title: 'Second conversation' }], cursor: null })
  const user = userEvent.setup()
  openApp()
  const history = await screen.findByRole('navigation', { name: 'Chat history' })
  await within(history).findByRole('button', { name: 'First conversation' })
  expect(history).toHaveAttribute('tabindex', '0')
  await user.click(within(history).getByRole('button', { name: 'More chats' }))
  expect(await within(history).findByRole('button', { name: 'Second conversation' })).toBeVisible()
  expect(within(history).getByRole('button', { name: 'First conversation' })).toBeVisible()
})

it('filters loaded chat titles and keeps New chat available in the compact sidebar', async () => {
  request.mockResolvedValue({
    chats: [
      { id: 'first', title: 'Routine case review' },
      { id: 'second', title: 'Internal audit' },
    ],
    cursor: null,
  })
  const user = userEvent.setup()
  openApp()
  const history = screen.findByRole('navigation', { name: 'Chat history' })
  await within(await history).findByRole('button', { name: 'Routine case review' })
  await user.click(screen.getByRole('button', { name: 'Search chat titles' }))
  const search = screen.getByRole('searchbox', { name: 'Search loaded chat titles' })
  expect(search).toHaveFocus()
  await user.type(search, 'AUDIT')
  expect(screen.getByRole('button', { name: 'Internal audit' })).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Routine case review' })).toBeNull()
  await user.type(screen.getByRole('textbox', { name: 'Your question' }), 'A draft question')
  await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
  expect(screen.queryByRole('navigation', { name: 'Chat history' })).toBeNull()
  const open = screen.getByRole('button', { name: 'Open sidebar' })
  expect(open).toHaveFocus()
  expect(open).toHaveAttribute('aria-expanded', 'false')
  expect(screen.getByRole('textbox', { name: 'Your question' })).toHaveValue('A draft question')
  await user.click(open)
  expect(screen.getByRole('button', { name: 'Internal audit' })).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
  await user.click(screen.getByRole('button', { name: 'New chat' }))
  expect(screen.getByRole('textbox', { name: 'Your question' })).toHaveValue('')
})

it('requires sign-in when loading history reports an expired session', async () => {
  request.mockRejectedValue(new SessionExpired())
  openApp()
  expect(await screen.findByRole('button', { name: 'Sign in' })).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Continue without saving' })).toBeNull()
})
