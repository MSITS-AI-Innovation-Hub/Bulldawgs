import { beforeEach, describe, expect, it, vi } from 'vitest'
import { sendChat, SessionExpired } from './api'
import { auth } from './auth'
vi.mock('./auth', () => ({ demoMode: false, auth: { token: vi.fn() } }))
const request = {
  question: 'Synthetic question',
  division: 'all',
  mode: 'evidence',
} as const
const signal = () => new AbortController().signal
beforeEach(() => {
  vi.mocked(auth.token).mockResolvedValue('access-token')
  vi.stubGlobal('fetch', vi.fn())
})
describe('live chat transport', () => {
  it('uses an access token and only the existing request fields', async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(
        JSON.stringify({
          answer: 'Synthetic',
          citations: [],
          status: 'retrieval_only',
        }),
      ),
    )
    expect((await sendChat(request, signal())).status).toBe('retrieval_only')
    expect(fetch).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer access-token',
        }),
        body: JSON.stringify(request),
      }),
    )
  })
  it('refreshes on 401 once then requires sign-in', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response('{}', { status: 401 }))
    await expect(sendChat(request, signal())).rejects.toBeInstanceOf(
      SessionExpired,
    )
    expect(auth.token).toHaveBeenCalledWith(true)
    expect(fetch).toHaveBeenCalledTimes(2)
  })
  it.each([
    [403, 'access'],
    [429, 'wait'],
    [503, 'unavailable'],
    [502, 'could not'],
  ])('handles HTTP %s without retry', async (status, message) => {
    vi.mocked(fetch).mockResolvedValue(
      new Response('not-json', { status: Number(status) }),
    )
    await expect(sendChat(request, signal())).rejects.toThrow(String(message))
    expect(fetch).toHaveBeenCalledTimes(1)
  })
  it('distinguishes grounding rejection from absent evidence', async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(
        JSON.stringify({ error: { code: 'OUTPUT_GROUNDING_BLOCKED' } }),
        { status: 422 },
      ),
    )
    await expect(sendChat(request, signal())).rejects.toThrow(
      'verified against the sources',
    )
  })
  it('retains network errors as connection messages', async () => {
    vi.mocked(fetch).mockRejectedValue(new TypeError('network'))
    await expect(sendChat(request, signal())).rejects.toThrow(
      'Unable to connect',
    )
  })
  it('times out and aborts the fetch', async () => {
    vi.useFakeTimers()
    vi.mocked(fetch).mockImplementation(
      (_url, init) =>
        new Promise((_resolve, reject) =>
          init?.signal?.addEventListener('abort', () =>
            reject(new DOMException('Aborted', 'AbortError')),
          ),
        ),
    )
    const pending = expect(sendChat(request, signal())).rejects.toThrow(
      'timed out',
    )
    await vi.advanceTimersByTimeAsync(35000)
    await pending
    vi.useRealTimers()
  })
})
