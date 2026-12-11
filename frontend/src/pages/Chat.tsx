import { Button, Heading, Input, Text, Textarea } from '../components/ui'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { UIEvent } from 'react'
import { scenarios } from '../mock'
import { demoMode, auth } from '../auth'
import { localChat, sendChat, SessionExpired } from '../api'
import { displayTurn, historyRequest, saveTurn } from '../chat-history'
import { useSession } from '../session'
import type { ChatRequest } from '../types'
import Sources from '../components/Sources'
import AnswerText from '../components/AnswerText'
import { visibleReviewNotes } from '../citation-display'
import { useVoiceDictation } from '../voice-dictation'
import Separator from '../components/Separator'
import type { ChatResponse } from '../types'

/** Turn ids start with a millisecond timestamp so they sort by time. */
function newTurnId(saved: boolean) {
  return saved ? `${Date.now()}-${crypto.randomUUID()}` : crypto.randomUUID()
}

/** Screen-reader text for an answer, without citation or bold marks. */
function answerAnnouncement(response: ChatResponse) {
  const text = response.answer.replace(/\s*\[S\d+\]/g, '').replace(/\*\*/g, '').trim()
  const state = response.status === 'insufficient_evidence'
    ? ' Insufficient evidence.'
    : response.status === 'conflicting_sources' ? ' Conflicting sources.' : ''
  const sources = response.citations.length
    ? ` ${response.citations.length} ${response.citations.length === 1 ? 'source' : 'sources'}.`
    : ''
  return `Answer: ${text}${state}${sources}`
}

const examplePrompts = demoMode
  ? [scenarios[1][1]]
  : [
      'What is the usual routine case review sample size, and what conditions apply?',
      'What happens when a consumer cannot be reached during a satisfaction call?',
      'When are timeliness checks performed, and who is notified if activity is missing?',
    ]

function showSourceNotes(mode: ChatRequest['mode'], status: ChatResponse['status']) {
  return mode === 'evidence' || status === 'conflicting_sources'
}

function chatViewport(element: HTMLDivElement | null) {
  if (!element) return null
  return getComputedStyle(element).overflowY === 'visible' ? element.parentElement : element
}

export default function Chat() {
  const {
    turns,
    setTurns,
    chats,
    setChats,
    activeChat,
    setActiveChat,
    setSignedIn,
  } = useSession()
  const [question, setQuestion] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [searchOpen, setSearchOpen] = useState(false)
  const [historyQuery, setHistoryQuery] = useState('')
  const dictation = useVoiceDictation((transcript) => {
    setQuestion((current) =>
      current && !/\s$/.test(current) ? `${current} ${transcript}` : current + transcript,
    )
  })
  const [busy, setBusy] = useState(false)
  // A single persistent live region announces status changes.
  const [announcement, setAnnouncement] = useState('')
  const announceTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const [error, setError] = useState('')
  const [sessionOnly, setSessionOnly] = useState(localChat)
  const savedHistory = !demoMode && !sessionOnly
  const [historyBusy, setHistoryBusy] = useState(false)
  const [historyUnavailable, setHistoryUnavailable] = useState(false)
  const [historyLoading, setHistoryLoading] = useState(!demoMode && !localChat)
  const [listCursor, setListCursor] = useState<string | null>(null)
  const [turnCursor, setTurnCursor] = useState<string | null>(null)
  const historyAction = useRef<AbortController | null>(null)
  const deletedChats = useRef(new Set<string>())
  const pending = useRef(new AbortController())
  const locked = useRef(false)
  const active = useRef(true)
  const input = useRef<HTMLTextAreaElement>(null)
  const historySearch = useRef<HTMLInputElement>(null)
  const messages = useRef<HTMLDivElement>(null)
  const olderMessages = useRef<HTMLButtonElement>(null)
  const followReplies = useRef(true)
  const readingPosition = useRef<{ article: HTMLElement; offset: number; restoreFocus: boolean } | null>(null)
  const visible = turns.filter((turn) => turn.chatId === activeChat)
  const query = historyQuery.trim().toLowerCase()
  const filteredChats = chats.filter((chat) => chat.deleting || chat.title.toLowerCase().includes(query))
  function announce(text: string) {
    // Clear first so repeated text is announced again.
    clearTimeout(announceTimer.current)
    setAnnouncement('')
    announceTimer.current = setTimeout(() => {
      if (active.current) setAnnouncement(text)
    }, 50)
  }
  function trackReadingPosition(event: UIEvent<HTMLElement>) {
    const viewport = chatViewport(messages.current)
    if (viewport !== event.currentTarget) return
    followReplies.current = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight <= 48
  }
  useEffect(() => {
    if (sidebarOpen && searchOpen) historySearch.current?.focus()
  }, [sidebarOpen, searchOpen])
  useEffect(() => {
    active.current = true
    return () => {
      active.current = false
      clearTimeout(announceTimer.current)
      pending.current.abort()
      historyAction.current?.abort()
    }
  }, [])
  useLayoutEffect(() => {
    const viewport = chatViewport(messages.current)
    if (!viewport) return
    const anchor = readingPosition.current
    readingPosition.current = null
    if (anchor && viewport.contains(anchor.article)) {
      const offset = anchor.article.getBoundingClientRect().top - viewport.getBoundingClientRect().top
      viewport.scrollTop += offset - anchor.offset
      if (anchor.restoreFocus && (document.activeElement === document.body ||
        document.activeElement === olderMessages.current))
        anchor.article.focus({ preventScroll: true })
    } else if (followReplies.current && activeChat) {
      viewport.scrollTop = viewport.scrollHeight
    }
  }, [turns, activeChat])
  useEffect(() => {
    if (!savedHistory) return
    const controller = new AbortController()
    void historyRequest('list', {}, controller.signal)
      .then((page) => {
        if (controller.signal.aborted) return
        setChats(page.chats)
        setListCursor(page.cursor)
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof SessionExpired) {
          setSignedIn(false)
          void auth.logout().catch(() => {})
        } else setHistoryUnavailable(true)
      })
      .finally(() => {
        if (!controller.signal.aborted) setHistoryLoading(false)
      })
    return () => controller.abort()
  }, [savedHistory, setChats, setSignedIn])

  async function historyActionRun(
    work: (signal: AbortSignal) => Promise<void>,
  ) {
    if (historyAction.current) return
    const controller = new AbortController()
    historyAction.current = controller
    setHistoryBusy(true)
    setError('')
    try {
      await work(controller.signal)
    } catch (cause) {
      if (controller.signal.aborted) return
      if (cause instanceof SessionExpired) {
        setSignedIn(false)
        void auth.logout().catch(() => {})
      } else
        setError(
          cause instanceof Error
            ? cause.message
            : 'Chat history is unavailable.',
        )
    } finally {
      historyAction.current = null
      if (!controller.signal.aborted) setHistoryBusy(false)
    }
  }

  function openChat(chatId: string, cursor?: string) {
    if (!cursor) {
      followReplies.current = true
      dictation.cancel()
    }
    const restoreFocus = document.activeElement === olderMessages.current
    if (!savedHistory) {
      setActiveChat(chatId)
      setQuestion('')
      setError('')
      input.current?.focus()
      return
    }
    void historyActionRun(async (signal) => {
      const page = await historyRequest('get', { chatId, cursor }, signal)
      signal.throwIfAborted()
      const viewport = chatViewport(messages.current)
      if (cursor && viewport && messages.current) {
        const top = viewport.getBoundingClientRect().top
        const article = Array.from(messages.current.querySelectorAll('article'))
          .find((item) => item.getBoundingClientRect().bottom > top)
        if (article) readingPosition.current = {
          article, offset: article.getBoundingClientRect().top - top, restoreFocus,
        }
      }
      setTurns((old) => {
        const incoming = page.turns.map(displayTurn)
        const existing = cursor
          ? old
          : old.filter((turn) => turn.chatId !== chatId)
        const ids = new Set(incoming.map((turn) => turn.id))
        return [...incoming, ...existing.filter((turn) => !ids.has(turn.id))]
      })
      setTurnCursor(page.cursor)
      setActiveChat(chatId)
      const count = page.turns.length
      if (!cursor) {
        setQuestion('')
        input.current?.focus({ preventScroll: true })
        const title = chats.find((chat) => chat.id === chatId)?.title
        announce(`Opened chat${title ? `: ${title}` : ''}. ${count} ${count === 1 ? 'message' : 'messages'}.`)
      } else announce(`Loaded ${count} older ${count === 1 ? 'message' : 'messages'}.`)
    })
  }

  function deleteChat(chatId: string, resume: boolean) {
    if (!resume && !window.confirm('Delete this chat and its saved sources?'))
      return
    function closeChat() {
      deletedChats.current.add(chatId)
      setTurns((old) => old.filter((turn) => turn.chatId !== chatId))
      if (activeChat === chatId) {
        dictation.cancel()
        setActiveChat(null)
        setTurnCursor(null)
        setQuestion('')
      }
    }
    if (!savedHistory) {
      closeChat()
      setChats((old) => old.filter((chat) => chat.id !== chatId))
      return
    }
    void historyActionRun(async (signal) => {
      let done = false
      while (!done) {
        const result = await historyRequest('delete', { chatId }, signal)
        signal.throwIfAborted()
        done = result.done
        closeChat()
        setChats((old) =>
          done
            ? old.filter((chat) => chat.id !== chatId)
            : old.map((chat) =>
                chat.id === chatId
                  ? { ...chat, title: 'Deleted conversation', deleting: true }
                  : chat,
              ),
        )
        // Stay under the API throttle.
        if (!done) await new Promise((resolve) => setTimeout(resolve, 600))
      }
      input.current?.focus()
    })
  }

  async function send(request: ChatRequest, retryId?: string) {
    if (
      dictation.state !== 'idle' ||
      locked.current ||
      historyLoading ||
      (savedHistory && historyUnavailable) ||
      historyAction.current
    )
      return
    if (!request.question.trim() || request.question.length > 1000) {
      setError('Enter a question between 1 and 1,000 characters.')
      input.current?.focus()
      return
    }
    const chatId = activeChat ?? crypto.randomUUID()
    if (!activeChat) followReplies.current = true
    if (!activeChat) setTurnCursor(null)
    if (!activeChat) {
      setChats((old) => [
        ...old,
        { id: chatId, title: request.question.trim().slice(0, 45) },
      ])
      setActiveChat(chatId)
    }
    const id = retryId ?? newTurnId(savedHistory)
    locked.current = true
    setBusy(true)
    announce('Searching…')
    dictation.cancel()
    setError('')
    setQuestion('')
    setTurns((old) =>
      retryId
        ? old.map((turn) => (turn.id === id ? { id, chatId, request } : turn))
        : [...old, { id, chatId, request }],
    )
    try {
      pending.current = new AbortController()
      const signal = pending.current.signal
      let result
      if (!savedHistory)
        result = {
          id,
          chatId,
          request,
          response: await sendChat(request, signal),
        }
      else {
        // Creation is idempotent.
        if (!activeChat || retryId) {
          await historyRequest(
            'create',
            { chatId, title: request.question.trim().slice(0, 45) },
            signal,
          )
        }
        result = await saveTurn(chatId, id, request, signal)
        signal.throwIfAborted()
        setChats((old) => {
          const current = old.find(
            (chat) => chat.id === chatId && !chat.deleting,
          )
          return current
            ? [current, ...old.filter((chat) => chat.id !== chatId)]
            : old
        })
      }
      setTurns((old) => old.map((turn) => (turn.id === id ? result : turn)))
      if (result.response) announce(answerAnnouncement(result.response))
    } catch (cause) {
      if (deletedChats.current.has(chatId)) return
      if (!active.current) {
        setTurns((old) =>
          old.map((turn) =>
            turn.id === id
              ? {
                  ...turn,
                  unresolved: savedHistory,
                  error:
                    'The request was interrupted. Check the saved reply before sending again.',
                }
              : turn,
          ),
        )
        return
      }
      if (cause instanceof SessionExpired) {
        setSignedIn(false)
        void auth.logout().catch(() => {})
        return
      }
      const message =
        cause instanceof Error
          ? !savedHistory
            ? cause.message
            : `${cause.message} The saved reply could not be confirmed.`
          : 'Request failed. Try again.'
      setTurns((old) =>
        old.map((turn) =>
          turn.id === id
            ? { ...turn, unresolved: savedHistory, error: message }
            : turn,
        ),
      )
      announce(`The question could not be answered. ${message}`)
      if (active.current && !savedHistory) setQuestion(request.question)
    } finally {
      if (active.current) {
        setBusy(false)
        if (document.activeElement === document.body && followReplies.current)
          input.current?.focus({ preventScroll: true })
      }
      locked.current = false
    }
  }
  return (
    <div className={sidebarOpen ? 'chat-workspace' : 'chat-workspace chat-workspace--compact'}>
      <aside className="chat-sidebar" aria-label="Conversations">
        <div className="chat-sidebar-controls">
          <div className="chat-sidebar-toolbar">
            {sidebarOpen && (
              <>
                <span className="chat-sidebar-title">Chats</span>
                <Button
                  className="sidebar-icon"
                  variant="quiet"
                  type="button"
                  aria-label="Search chat titles"
                  title="Search chat titles"
                  aria-expanded={searchOpen}
                  aria-controls="history-search"
                  onClick={() => {
                    setSearchOpen(!searchOpen)
                    setHistoryQuery('')
                  }}
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                    <circle cx="10.5" cy="10.5" r="5.5" />
                    <path d="m15 15 4 4" />
                  </svg>
                </Button>
              </>
            )}
            <Button
              className="sidebar-icon"
              variant="quiet"
              type="button"
              aria-label={sidebarOpen ? 'Collapse sidebar' : 'Open sidebar'}
              title={sidebarOpen ? 'Collapse sidebar' : 'Open sidebar'}
              aria-expanded={sidebarOpen}
              aria-controls="chat-sidebar-body"
              onClick={() => setSidebarOpen(!sidebarOpen)}
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <rect x="3.5" y="4.5" width="17" height="15" rx="3" />
                <path d="M9 5v14" />
                {!sidebarOpen && <path d="m13 9 3 3-3 3" />}
              </svg>
            </Button>
          </div>
          <Button
            className="new-chat"
            variant="quiet"
            type="button"
            aria-label="New chat"
            title="New chat"
            disabled={busy || historyBusy}
            onClick={() => {
              setActiveChat(null)
              dictation.cancel()
              setTurnCursor(null)
              setQuestion('')
              setError('')
              input.current?.focus()
            }}
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M11 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-5M10 14l1-3 7-7 2 2-7 7-3 1Z" />
            </svg>
            {sidebarOpen && 'New chat'}
          </Button>
        </div>
        <div id="chat-sidebar-body" className="chat-sidebar-body" hidden={!sidebarOpen}>
          <div id="history-search" hidden={!searchOpen}>
            <label className="chat-input-label" htmlFor="history-query">Search loaded chat titles</label>
            <Input
              id="history-query"
              ref={historySearch}
              type="search"
              placeholder="Search loaded chats"
              value={historyQuery}
              onChange={(event) => setHistoryQuery(event.target.value)}
            />
          </div>
          <nav aria-label="Chat history" tabIndex={chats.length ? 0 : undefined}>
            {query && !filteredChats.length && <Text tone="muted" role="status">No loaded chats match.</Text>}
            {filteredChats.map((chat) => (
              <div className="saved-chat-row" key={chat.id}>
                {!chat.deleting && (
                  <Button
                    className={
                      activeChat === chat.id ? 'chat-link active' : 'chat-link'
                    }
                    aria-current={activeChat === chat.id ? 'true' : undefined}
                    disabled={busy || historyBusy}
                    onClick={() => openChat(chat.id)}
                  >
                    {chat.title}
                  </Button>
                )}
                <Button
                  variant={chat.deleting ? 'secondary' : 'primary'}
                  className={chat.deleting ? undefined : 'chat-delete'}
                  type="button"
                  aria-label={
                    chat.deleting
                      ? 'Resume deletion'
                      : 'Delete chat: ' + chat.title
                  }
                  title={chat.deleting ? undefined : 'Delete chat'}
                  disabled={historyBusy || historyLoading}
                  onClick={() => deleteChat(chat.id, !!chat.deleting)}
                >
                  {chat.deleting ? (
                    'Resume deletion'
                  ) : (
                    <svg
                      aria-hidden="true"
                      viewBox="0 0 24 24"
                      width="18"
                      height="18"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.7"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5" />
                    </svg>
                  )}
                </Button>
              </div>
            ))}
            {historyUnavailable && savedHistory && (
              <div role="status">
                Saved history is unavailable.
                <Button
                  variant="text"
                  disabled={busy || historyBusy || historyLoading}
                  onClick={() => {
                    setSessionOnly(true)
                    setActiveChat(null)
                    setChats([])
                    setTurns([])
                    setListCursor(null)
                    setTurnCursor(null)
                    setHistoryLoading(false)
                    setError('')
                    input.current?.focus()
                  }}
                >
                  Continue without saving
                </Button>
              </div>
            )}
            {sessionOnly && (
              <Text tone="muted">Session only. New chats will not be saved.</Text>
            )}
            {listCursor && (
              <Button
                variant="text"
                disabled={busy || historyBusy}
                onClick={() =>
                  void historyActionRun(async (signal) => {
                    const page = await historyRequest(
                      'list',
                      { cursor: listCursor },
                      signal,
                    )
                    signal.throwIfAborted()
                    setChats((old) => [
                      ...old,
                      ...page.chats.filter(
                        (chat) => !old.some((item) => item.id === chat.id),
                      ),
                    ])
                    setListCursor(page.cursor)
                  })
                }
              >
                More chats
              </Button>
            )}
          </nav>
          {demoMode && (
            <details className="demo-scenarios">
              <summary>Demo examples</summary>
              {scenarios.filter(([id]) => id !== 'evidence').map(([id, text]) => (
                <Button
                  className="example"
                  disabled={busy}
                  key={id}
                  onClick={() => {
                    setQuestion(text)
                    input.current?.focus()
                  }}
                >
                  {text}
                </Button>
              ))}
            </details>
          )}
        </div>
      </aside>
      <section
        className={visible.length ? 'chat-content' : 'chat-content chat-content--empty'}
        aria-labelledby="chat-title"
        onScroll={trackReadingPosition}
      >
        <Heading as="h1" id="chat-title" className="sr-only">
          Chat
        </Heading>
        <div
          className="message-scroll"
          ref={messages}
          role="region"
          aria-label="Messages"
          tabIndex={visible.length ? 0 : undefined}
          onScroll={trackReadingPosition}
        >
          <div
            className="messages"
            role="log"
            aria-live="off"
            aria-busy={historyBusy || undefined}
            aria-label="Conversation history"
          >
            {turnCursor && activeChat && (
              <Button
                ref={olderMessages}
                variant="secondary"
                disabled={busy || historyBusy}
                onClick={() => openChat(activeChat, turnCursor)}
              >
                Load older messages
              </Button>
            )}
            {visible.map((turn, i) => (
              <article className="turn" key={turn.id} tabIndex={-1}>
                <div className="user-message">
                  <span className="sr-only">You: </span>
                  <p className="preserve">{turn.request.question}</p>
                  {turn.response?.interpreted_as && (
                    // Show the rewritten follow-up so the user can check it.
                    <details className="interpreted-as">
                      <summary>How this question was read</summary>
                      <div>{turn.response.interpreted_as}</div>
                    </details>
                  )}
                </div>
                <div className="assistant-message">
                  <Heading as="h2" className="sender">
                    Program Integrity Assistant<span className="sr-only">, answer {i + 1}</span>
                  </Heading>
                  {turn.error ? (
                    <div className="ui-text--error">
                      <p>{turn.error}</p>
                      <Button
                        variant="text"
                        disabled={busy}
                        onClick={() =>
                          void send(
                            turn.request,
                            turn.unresolved ? turn.id : undefined,
                          )
                        }
                      >
                        {turn.unresolved
                          ? 'Check saved reply'
                          : `Retry question ${i + 1}`}
                      </Button>
                    </div>
                  ) : turn.response ? (
                    <>
                      <Text tone="muted">Draft: advisory only</Text>
                      <AnswerText answer={turn.response.answer} citations={turn.response.citations} prefix={turn.id} />
                      {turn.response.warnings?.some((warning) => warning.code === 'LOW_RELEVANCE') && (
                        <aside className="source-warning" role="note">
                          <strong>Check against the sources</strong>
                          <p>The automated check flagged a possible mismatch between the question and this answer.</p>
                        </aside>
                      )}
                      {(turn.response.status === 'conflicting_sources' ||
                        turn.response.status === 'insufficient_evidence') && (
                        <p className="response-state">
                          {turn.response.status.replaceAll('_', ' ')}
                        </p>
                      )}
                      {!!turn.response.citations.length && (
                        <details className="response-sources">
                          <summary>
                            Sources<Separator />{turn.response.citations.length}
                            {showSourceNotes(turn.request.mode, turn.response.status) && turn.response.citations.some(
                              (source) => visibleReviewNotes(source.review_notes),
                            ) && <><Separator />Review needed</>}
                          </summary>
                          <Sources
                            prefix={turn.id}
                            citations={turn.response.citations}
                            showReviewNotes={showSourceNotes(turn.request.mode, turn.response.status)}
                          />
                        </details>
                      )}
                    </>
                  ) : (
                    <Text tone="muted">Searching…</Text>
                  )}
                </div>
              </article>
            ))}
          </div>
        </div>
        <div className="composer-area">
          {!visible.length && <Heading as="h2" className="chat-welcome">How can I help?</Heading>}
          <form
            className="composer"
            noValidate
            onSubmit={(event) => {
              event.preventDefault()
              void send({ question, division: 'all', mode: 'answer' })
            }}
          >
            <label className="sr-only" htmlFor="question">
              Your question
            </label>
            <Textarea
              id="question"
              ref={input}
              rows={2}
              placeholder="Message Program Integrity Assistant"
              value={question}
              readOnly={busy}
              aria-disabled={busy || undefined}
              aria-invalid={!!error}
              aria-describedby="question-help question-error"
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === 'Enter' &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault()
                  void send({ question, division: 'all', mode: 'answer' })
                }
              }}
            />
            <div className="composer-tools">
              <Button
                className="composer-icon dictation-button"
                variant="secondary"
                type="button"
                aria-label={dictation.state === 'listening'
                  ? 'Stop voice dictation'
                  : dictation.state === 'preparing' ? 'Cancel voice dictation' : 'Start voice dictation'}
                data-listening={(dictation.state === 'listening' || dictation.state === 'preparing') || undefined}
                disabled={busy || historyBusy || dictation.state === 'stopping'}
                onClick={dictation.toggle}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                  {dictation.state === 'idle' ? (
                    <>
                      <rect x="9" y="3" width="6" height="11" rx="3" />
                      <path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3" />
                    </>
                  ) : (
                    <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
                  )}
                </svg>
              </Button>
              <Button
                className="composer-icon send-button"
                type="submit"
                disabled={
                  busy ||
                  historyLoading ||
                  historyBusy ||
                  dictation.state !== 'idle' ||
                  (savedHistory && historyUnavailable)
                }
                aria-label="Send message"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M12 19V5m-6 6 6-6 6 6" />
                </svg>
              </Button>
            </div>
            <p className="sr-only" id="question-help">
              Maximum 1,000 characters. Enter sends; Shift+Enter adds a line.
              {demoMode && 'Demo responses use synthetic sources. '}
              Questions are processed independently.
            </p>
          </form>
          <Text className="dictation-status" role="status">{dictation.message}</Text>
          <p className="sr-only" role="status">{announcement}</p>
          <Text tone="error" id="question-error" role="alert">
            {error}
          </Text>
          {!visible.length && (
            <div className="chat-example">
              <Text tone="muted">Try an example prompt</Text>
              <div className="chat-example-prompts">
                {examplePrompts.map((prompt) => (
                  <Button
                    key={prompt}
                    type="button"
                    variant="secondary"
                    disabled={busy || !!question.trim() || dictation.state !== 'idle'}
                    onClick={() => {
                      setQuestion(prompt)
                      input.current?.focus()
                    }}
                  >
                    {prompt}
                  </Button>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
