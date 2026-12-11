import config from './config'
import { auth, demoMode } from './auth'
import { chatService } from './mock'
import type { ChatRequest, ChatResponse } from './types'
export const localChat = import.meta.env.DEV && import.meta.env.VITE_LOCAL_CHAT === '1'
export class SessionExpired extends Error {}
export const chatErrorMessages: Record<string, string> = {
  INPUT_SAFETY_BLOCKED:
    'This request could not be processed safely. Rephrase it without personal case information.',
  OUTPUT_SAFETY_BLOCKED:
    'The generated answer did not pass safety checks. Try a different question.',
  OUTPUT_GROUNDING_BLOCKED:
    'An answer could not be verified against the sources. Try a more specific question or review the sources.',
  OUTPUT_VERIFICATION_BLOCKED:
    'The answer could not be verified. Please try again.',
  GUARDRAIL_BLOCKED: 'The request or answer did not pass verification.',
  INVALID_MODEL_RESPONSE:
    'A verifiable answer could not be produced. Please try again.',
  INCOMPLETE_MODEL_RESPONSE:
    'A verifiable answer could not be completed. Please try again.',
}
export async function sendChat(
  request: ChatRequest,
  signal: AbortSignal,
): Promise<ChatResponse> {
  if (demoMode) return chatService.send(request)
  return authenticatedChatPost(
    localChat ? '/local-chat' : config.endpoint,
    request,
    signal,
    parseChatResponse,
  )
}

export async function authenticatedChatPost<T>(
  endpoint: string,
  request: object,
  signal: AbortSignal,
  parse: (status: number, body: unknown) => T,
): Promise<T> {
  const controller = new AbortController()
  const abort = () => controller.abort()
  signal.addEventListener('abort', abort, { once: true })
  if (signal.aborted) controller.abort()
  const timer = setTimeout(abort, 35000)
  try {
    let token: string
    try {
      token = await auth.token()
    } catch {
      throw new SessionExpired('Please sign in again.')
    }
    const call = () =>
      fetch(endpoint, {
        method: 'POST',
        signal: controller.signal,
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(request),
      })
    let response = await call()
    if (response.status === 401) {
      try {
        token = await auth.token(true)
      } catch {
        throw new SessionExpired('Please sign in again.')
      }
      response = await call()
    }
    if (response.status === 401)
      throw new SessionExpired('Your session expired. Please sign in again.')
    const body = await response.json().catch(() => null)
    return parse(response.status, body)
  } catch (error) {
    if (controller.signal.aborted)
      throw new Error(
        'The request timed out or was cancelled. Please try again.',
        { cause: error },
      )
    if (error instanceof TypeError)
      throw new Error(
        'Unable to connect. Check your connection and try again.',
        { cause: error },
      )
    throw error
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', abort)
  }
}

function parseChatResponse(status: number, value: unknown): ChatResponse {
  const body = value as
    (ChatResponse & { error?: { code: string; message: string } }) | null
  if (status >= 200 && status < 300) {
    if (
      !body ||
      typeof body.answer !== 'string' ||
      !Array.isArray(body.citations) ||
      ![
        'answered',
        'conflicting_sources',
        'insufficient_evidence',
        'retrieval_only',
      ].includes(body.status)
    )
      throw new Error(
        'The service returned an invalid response. Please try again.',
      )
    return body
  }
  if (status === 403)
    throw new Error('You do not have access to this chat service.')
  if (status === 429)
    throw new Error('Please wait briefly before trying again.')
  if (body?.error && Object.hasOwn(chatErrorMessages, body.error.code))
    throw new Error(chatErrorMessages[body.error.code])
  if (status === 400 && typeof body?.error?.message === 'string')
    throw new Error(body.error.message)
  if (status === 503)
    throw new Error('The service is temporarily unavailable. Try again later.')
  throw new Error('The request could not be completed. Please try again.')
}
