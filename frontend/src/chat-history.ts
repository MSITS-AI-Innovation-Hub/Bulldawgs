import config from './config'
import { authenticatedChatPost, chatErrorMessages } from './api'
import type { ChatRequest, ChatResponse, ChatThread, Turn } from './types'

type SavedTurn = Omit<Turn, 'error'> & {
  error?: { code: string; message: string }
  response?: ChatResponse
  pending?: boolean
}
type Routes = {
  list: { chats: ChatThread[]; cursor: string | null }
  create: ChatThread
  get: { turns: SavedTurn[]; cursor: string | null }
  turn: { turn: SavedTurn }
  delete: { done: boolean }
}

export function historyRequest<Route extends keyof Routes>(
  route: Route,
  body: object,
  signal: AbortSignal,
) {
  return authenticatedChatPost<Routes[Route]>(
    `${config.endpoint}/history/${route}`,
    body,
    signal,
    (status, value) => {
      const payload = value as { error?: { message: string } } | null
      if (status >= 200 && status < 300 && payload)
        return payload as Routes[Route]
      throw new Error(
        payload?.error?.message ||
          (status === 429
            ? 'Please wait briefly before trying again.'
            : 'Chat history is unavailable. Please try again.'),
      )
    },
  )
}

export function displayTurn({ error, pending, ...turn }: SavedTurn): Turn {
  return {
    ...turn,
    ...(error && {
      error: Object.hasOwn(chatErrorMessages, error.code)
        ? chatErrorMessages[error.code]
        : error.message,
    }),
    ...(pending && {
      unresolved: true,
      error: 'Reply still pending. Check again shortly.',
    }),
  }
}

export async function saveTurn(
  chatId: string,
  turnId: string,
  request: ChatRequest,
  signal: AbortSignal,
) {
  const result = await historyRequest(
    'turn',
    { chatId, turnId, request },
    signal,
  )
  return displayTurn(result.turn)
}
