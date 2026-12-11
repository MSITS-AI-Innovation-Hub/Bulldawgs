import { Badge, Button, Card, Heading, Input, Select, Text, Textarea } from '../components/ui'
import { useEffect, useRef, useState } from 'react'
import { useBlocker, useSearchParams } from 'react-router-dom'
import { auth } from '../auth'
import { SessionExpired } from '../api'
import { runbookRequest, RunbookError } from '../runbook-api'
import type {
  Answer,
  Brief,
  Catalog,
  Intake,
  Question,
  ReviewStatus,
  RunSummary,
  RunView,
  Version,
} from '../runbook-api'
import { useSession } from '../session'
import RunbookEditor from '../components/RunbookEditor'
import RunbookViewer from '../components/RunbookViewer'
import Separator from '../components/Separator'

const statuses: ReviewStatus[] = ['draft', 'reviewed', 'final']
const emptyIntake: Intake = { division: '', process: '', description: '' }
const dateFormat = new Intl.DateTimeFormat('en-US', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'America/Chicago',
})
const formatDate = (value: string) =>
  Number.isNaN(Date.parse(value)) ? '—' : dateFormat.format(new Date(value))

export default function Runbooks() {
  const { setSignedIn, dirty, setDirty, activeRun, setActiveRun } = useSession()
  const [params, setParams] = useSearchParams()
  const runId = params.get('run')
  const [library, setLibrary] = useState<RunSummary[] | null>(null)
  const [libraryRevision, setLibraryRevision] = useState(0)
  const [catalogLabels, setCatalogLabels] = useState<Catalog | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [intake, setIntake] = useState<Intake>(emptyIntake)
  const [questions, setQuestions] = useState<Question[]>([])
  const [answers, setAnswers] = useState<Answer[]>([])
  const [round, setRound] = useState(1)
  const [brief, setBrief] = useState<Brief | null>(null)
  const [view, setView] = useState<RunView | null>(null)
  const [history, setHistory] = useState<Version[] | null>(null)
  // Saved only by the button: arrow keys change a closed select's value.
  const [statusPick, setStatusPick] = useState<{ key: string; value: ReviewStatus } | null>(null)
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState<Error | null>(null)
  const [poll, setPoll] = useState(0)
  const [jobState, setJobState] = useState<
    'checking' | 'failed' | 'interrupted' | 'done'
  >('checking')
  const action = useRef<AbortController | null>(null)
  const stage = useRef<HTMLHeadingElement>(null)
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && currentLocation.pathname !== nextLocation.pathname,
  )
  useEffect(() => {
    if (blocker.state === 'blocked') {
      if (window.confirm('Discard unsaved runbook edits?')) {
        setDirty(false)
        blocker.proceed()
      } else blocker.reset()
    }
  }, [blocker, setDirty])
  useEffect(
    () => () => {
      action.current?.abort()
      setDirty(false)
    },
    [setDirty],
  )
  function focusStage() {
    requestAnimationFrame(() => stage.current?.focus())
  }
  function showError(cause: unknown) {
    if (cause instanceof SessionExpired) {
      setSignedIn(false)
      void auth.logout().catch(() => {})
      return
    }
    setError(
      cause instanceof Error ? cause : new Error('The runbook request failed.'),
    )
    if (cause instanceof RunbookError && cause.field) {
      const field = cause.field
      requestAnimationFrame(() => {
        let path = field
        while (path) {
          const target = document.querySelector<HTMLElement>(
            `[data-field="${CSS.escape(path)}"]`,
          )
          if (target) {
            target.focus()
            return
          }
          const parent = path.replace(/(?:\.[^.[]+|\[\d+\])$/, '')
          path = parent === path ? '' : parent
        }
      })
    }
  }
  async function perform(
    label: string,
    work: (signal: AbortSignal) => Promise<void>,
  ) {
    if (action.current) return
    const controller = new AbortController()
    action.current = controller
    setError(null)
    setMessage('')
    setBusy(label)
    try {
      await work(controller.signal)
    } catch (cause) {
      if (!controller.signal.aborted) showError(cause)
    } finally {
      if (!controller.signal.aborted) {
        action.current = null
        setBusy('')
      }
    }
  }
  useEffect(() => {
    const controller = new AbortController()
    void runbookRequest('list', {}, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setLibrary(result.runbooks)
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof SessionExpired) {
          setSignedIn(false)
          void auth.logout().catch(() => {})
        } else
          setError(
            cause instanceof Error
              ? cause
              : new Error('Could not load runbooks.'),
          )
      })
    return () => controller.abort()
  }, [libraryRevision, setSignedIn])
  const hasRunbooks = !!library?.length
  useEffect(() => {
    if (!hasRunbooks || catalogLabels) return
    const controller = new AbortController()
    void runbookRequest('form', {}, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setCatalogLabels(result)
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted && cause instanceof SessionExpired) {
          setSignedIn(false)
          void auth.logout().catch(() => {})
        }
      })
    return () => controller.abort()
  }, [catalogLabels, hasRunbooks, setSignedIn])
  useEffect(() => {
    if (!runId) return
    setActiveRun((current) => current ?? runId)
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function check() {
      try {
        const result = await runbookRequest(
          'status',
          { run_id: runId },
          controller.signal,
        )
        if (controller.signal.aborted) return
        if (result.status === 'running')
          timer = setTimeout(() => void check(), 4000)
        else if (result.status === 'failed') {
          setActiveRun((current) => (current === runId ? null : current))
          setJobState('failed')
          setError(new Error(result.error.message))
        } else {
          setActiveRun((current) => (current === runId ? null : current))
          setJobState('done')
          setView(result)
          setParams({}, { replace: true })
          setLibraryRevision((revision) => revision + 1)
          requestAnimationFrame(() => stage.current?.focus())
        }
      } catch (cause) {
        if (controller.signal.aborted) return
        if (cause instanceof SessionExpired) {
          setSignedIn(false)
          void auth.logout().catch(() => {})
        } else {
          if (cause instanceof RunbookError && cause.status === 404) {
            setActiveRun((current) => (current === runId ? null : current))
            setJobState('failed')
          } else {
            setJobState('interrupted')
          }
          setError(
            cause instanceof Error
              ? cause
              : new Error('Could not check generation status.'),
          )
        }
      }
    }
    void check()
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [runId, poll, setParams, setSignedIn, setActiveRun])
  function updateLibrary(next: RunView) {
    setLibrary((previous) => [
      {
        ...(previous ?? []).find((item) => item.run_id === next.run_id),
        run_id: next.run_id,
        title: next.runbook.title,
        review_status: next.review_status,
        current_version: next.current_version,
        updated: next.saved,
      },
      ...(previous ?? []).filter((item) => item.run_id !== next.run_id),
    ])
  }
  function abandonEdits() {
    if (dirty && !window.confirm('Discard unsaved runbook edits?')) return false
    setDirty(false)
    setEditing(false)
    return true
  }
  function openRun(id: string, version?: number) {
    if (!abandonEdits()) return
    void perform('Opening runbook…', async (signal) => {
      const next = await runbookRequest('get', { run_id: id, version }, signal)
      signal.throwIfAborted()
      setView(next)
      setCatalog(null)
      setBrief(null)
      setHistory(null)
      focusStage()
    })
  }
  function newRun() {
    if (activeRun || !abandonEdits()) return
    void perform('Loading form…', async (signal) => {
      const next = catalogLabels ?? (await runbookRequest('form', {}, signal))
      signal.throwIfAborted()
      setCatalogLabels(next)
      setCatalog(next)
      setIntake(emptyIntake)
      setRound(1)
      setAnswers([])
      setQuestions([])
      setBrief(null)
      setView(null)
      setHistory(null)
      focusStage()
    })
  }
  function clarify(nextAnswers: Answer[]) {
    void perform('Preparing brief…', async (signal) => {
      const result = await runbookRequest(
        'turn',
        { ...intake, round, answers: nextAnswers },
        signal,
      )
      signal.throwIfAborted()
      setAnswers(nextAnswers)
      if (result.status === 'ready') {
        setBrief(result.brief)
        setQuestions([])
      } else {
        setRound(result.round + 1)
        setQuestions(result.questions)
      }
      focusStage()
    })
  }
  function generate() {
    if (!brief) return
    void perform('Starting draft…', async (signal) => {
      const result = await runbookRequest('draft', { brief }, signal)
      signal.throwIfAborted()
      setCatalog(null)
      setBrief(null)
      setJobState('checking')
      setActiveRun(result.run_id)
      setParams({ run: result.run_id })
      focusStage()
    })
  }
  function save(changes: object) {
    if (!view) return
    void perform('Saving version…', async (signal) => {
      const updated = await runbookRequest(
        'save',
        { run_id: view.run_id, base_version: view.version, ...changes },
        signal,
      )
      signal.throwIfAborted()
      setView(updated)
      updateLibrary(updated)
      setHistory(null)
      setEditing(false)
      setDirty(false)
      setMessage(`Saved version ${updated.version}.`)
      focusStage()
    })
  }
  const division = catalog?.divisions.find(
    (option) => option.code === intake.division,
  )
  const locked = !!runId || !!busy
  const viewKey = view ? `${view.run_id}-${view.version}` : ''
  const statusChoice = statusPick?.key === viewKey ? statusPick.value : ''
  const errorField = error instanceof RunbookError ? error.field : undefined
  const invalid = (name: string) =>
    ({
      'data-field': name,
      ...(errorField === name && { 'aria-invalid': true, 'aria-describedby': 'runbook-error' }),
    })
  const statusText = busy || message || (runId && jobState === 'checking' ? 'Generating draft…' : '')
  return (
    <>
      <div className="page-heading">
        <Heading as="h1">Documents</Heading>
        <Button disabled={locked || !!activeRun} onClick={newRun}>
          New runbook
        </Button>
      </div>
      {/* Always rendered so screen readers announce updates. */}
      <p role="status" className={statusText ? undefined : 'sr-only'}>{statusText}</p>
      {error && (
        <div role="alert" className="ui-text--error" id="runbook-error">
          <p>{error.message}</p>
          {error instanceof RunbookError && error.status === 409 && view && (
            <Button variant="secondary" onClick={() => openRun(view.run_id)}>
              Reload latest version
            </Button>
          )}
        </div>
      )}
      {runId ? (
        <Card>
          <Heading as="h2" ref={stage} tabIndex={-1}>
            Runbook generation
          </Heading>
          {jobState === 'checking' && (
            <p>
              Most drafts take about a minute. Generation continues if you leave
              this page.
            </p>
          )}
          {jobState === 'interrupted' && (
            <Button
              onClick={() => {
                setError(null)
                setJobState('checking')
                setPoll((value) => value + 1)
              }}
            >
              Resume status check
            </Button>
          )}
          <Button
            variant="secondary"
            onClick={() => {
              setParams({})
              setJobState('checking')
              setError(null)
              focusStage()
            }}
          >
            Back to library
          </Button>
        </Card>
      ) : catalog ? (
        <Card>
          <Heading as="h2" ref={stage} tabIndex={-1}>
            {brief
              ? 'Confirm brief'
              : questions.length
                ? 'Follow-up questions'
                : 'New runbook'}
          </Heading>
          {brief ? (
            <form
              onSubmit={(event) => {
                event.preventDefault()
                generate()
              }}
            >
              <p>{brief.process_title}</p>
              <label htmlFor="run-summary">Summary</label>
              <Textarea
                id="run-summary"
                data-field="summary"
                value={brief.summary}
                maxLength={1200}
                required
                onChange={(event) =>
                  setBrief({ ...brief, summary: event.target.value })
                }
              />
              {brief.details.map((detail, index) => (
                <div key={index}>
                  <label htmlFor={`run-detail-${index}`}>{detail.name}</label>
                  <Input
                    id={`run-detail-${index}`}
                    maxLength={300}
                    value={detail.value}
                    onChange={(event) =>
                      setBrief({
                        ...brief,
                        details: brief.details.map((item, i) =>
                          i === index
                            ? { ...item, value: event.target.value }
                            : item,
                        ),
                      })
                    }
                  />
                </div>
              ))}
              <div className="actions">
                <Button disabled={locked}>Generate draft</Button>
              </div>
            </form>
          ) : questions.length ? (
            <form
              key={round}
              onSubmit={(event) => {
                event.preventDefault()
                const data = new FormData(event.currentTarget)
                clarify([
                  ...answers,
                  ...questions.flatMap((question) => {
                    const other = String(data.get(`${question.id}-other`) ?? '').trim()
                    const answer = other || String(data.get(question.id) ?? '').trim()
                    return answer ? [{ question: question.text, answer }] : []
                  }),
                ])
              }}
            >
              {questions.map((question) =>
                question.choices.length ? (
                  // Radio buttons are announced more reliably than a datalist.
                  <fieldset className="choice-group" key={question.id}>
                    <legend>{question.text}</legend>
                    {question.choices.map((choice, index) => (
                      <label className="choice" key={choice} htmlFor={`run-${question.id}-${index}`}>
                        <input type="radio" id={`run-${question.id}-${index}`} name={question.id} value={choice} />
                        {choice}
                      </label>
                    ))}
                    <label htmlFor={`run-${question.id}-other`}>Other answer (optional)</label>
                    <Input id={`run-${question.id}-other`} name={`${question.id}-other`} maxLength={500} />
                  </fieldset>
                ) : (
                  <div key={question.id}>
                    <label htmlFor={`run-${question.id}`}>{question.text}</label>
                    <Input id={`run-${question.id}`} name={question.id} maxLength={500} />
                  </div>
                ),
              )}
              <div className="actions">
                <Button disabled={locked}>Continue</Button>
              </div>
            </form>
          ) : (
            <form
              onSubmit={(event) => {
                event.preventDefault()
                clarify([])
              }}
            >
              <label htmlFor="run-division">Division</label>
              <Select
                id="run-division"
                {...invalid('division')}
                value={intake.division}
                required
                onChange={(event) =>
                  setIntake({
                    ...intake,
                    division: event.target.value,
                    process: '',
                  })
                }
              >
                <option value="">Choose division</option>
                {catalog.divisions.map((item) => (
                  <option key={item.code} value={item.code}>
                    {item.label}
                  </option>
                ))}
              </Select>
              <label htmlFor="run-process">Process</label>
              <Select
                id="run-process"
                {...invalid('process')}
                value={intake.process}
                disabled={!division}
                onChange={(event) =>
                  setIntake({ ...intake, process: event.target.value })
                }
              >
                <option value="">Not sure</option>
                {division?.processes.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.title}
                  </option>
                ))}
              </Select>
              <label htmlFor="run-description">Task description</label>
              <Textarea
                id="run-description"
                {...invalid('description')}
                value={intake.description}
                minLength={catalog.description.min}
                maxLength={catalog.description.max}
                required
                onChange={(event) =>
                  setIntake({ ...intake, description: event.target.value })
                }
              />
              <details>
                <summary>Optional details</summary>
                {catalog.fields.map((field) => (
                  <div key={field.id}>
                    <label htmlFor={`run-${field.id}`}>{field.label}</label>
                    <Input
                      id={`run-${field.id}`}
                      {...invalid(field.id)}
                      maxLength={120}
                      onChange={(event) =>
                        setIntake({ ...intake, [field.id]: event.target.value })
                      }
                    />
                  </div>
                ))}
              </details>
              <div className="actions">
                <Button disabled={locked}>Continue</Button>
              </div>
            </form>
          )}
          <Button
            variant="text"
            disabled={locked}
            onClick={() => {
              setCatalog(null)
              setBrief(null)
              setError(null)
            }}
          >
            Cancel creation
          </Button>
        </Card>
      ) : view ? (
        <>
          <Card>
            <Heading as="h2" ref={stage} tabIndex={-1}>
              Version {view.version}<Separator />
              <Badge tone={view.review_status}>{view.review_status}</Badge>
            </Heading>
            <Text tone="muted">
              {formatDate(view.saved)}
              {view.saved_by && <><Separator />{view.saved_by}</>}
            </Text>
            <div className="actions">
              <Button
                variant="secondary"
                disabled={locked}
                onClick={() => {
                  if (abandonEdits()) {
                    setView(null)
                    setHistory(null)
                    setError(null)
                    focusStage()
                  }
                }}
              >
                Back to library
              </Button>
              <Button
                disabled={editing}
                aria-disabled={locked || undefined}
                onClick={() => {
                  if (locked) return
                  void perform('Preparing Word download…', async (signal) => {
                    const latest = await runbookRequest(
                      'get',
                      { run_id: view.run_id, version: view.version },
                      signal,
                    )
                    signal.throwIfAborted()
                    const url = new URL(latest.download_url)
                    if (url.protocol !== 'https:')
                      throw new Error('Invalid Word download URL.')
                    const link = document.createElement('a')
                    link.href = url.href
                    link.rel = 'noreferrer'
                    link.click()
                  })
                }}
              >
                Download Word
              </Button>
              {!view.editable.locked && !editing && (
                <Button
                  variant="secondary"
                  disabled={locked}
                  onClick={() => {
                    setEditing(true)
                    setError(null)
                  }}
                >
                  Edit runbook
                </Button>
              )}
              <Button
                variant="secondary"
                disabled={editing}
                aria-disabled={locked || undefined}
                onClick={() => {
                  if (locked) return
                  if (history) setHistory(null)
                  else
                    void perform('Loading version history…', async (signal) => {
                      const result = await runbookRequest(
                        'history',
                        { run_id: view.run_id },
                        signal,
                      )
                      signal.throwIfAborted()
                      setHistory(result.versions)
                    })
                }}
              >
                {history ? 'Hide history' : 'Version history'}
              </Button>
            </div>
            {!editing && view.version === view.current_version && (
              <>
                <label htmlFor="review-status">Review status</label>
                <div className="status-control">
                  <Select
                    id="review-status"
                    disabled={locked}
                    value={statusChoice || view.review_status}
                    onChange={(event) => setStatusPick({ key: viewKey, value: event.target.value as ReviewStatus })}
                  >
                    {statuses.map((status) => (
                      <option key={status} value={status}>
                        {status[0].toUpperCase() + status.slice(1)}
                      </option>
                    ))}
                  </Select>
                  <Button
                    variant="secondary"
                    type="button"
                    aria-disabled={locked || !statusChoice || statusChoice === view.review_status || undefined}
                    onClick={() => {
                      if (locked || !statusChoice || statusChoice === view.review_status) return
                      if (statusChoice === 'final' && !window.confirm(
                        'Mark this runbook Final? A final runbook cannot be edited until it is set back to Draft.',
                      )) return
                      save({ review_status: statusChoice })
                    }}
                  >
                    Update status
                  </Button>
                </div>
              </>
            )}
            {view.editable.locked && (
              <Text tone="muted">
                {view.version !== view.current_version
                  ? 'This version is read-only.'
                  : 'Set status to Draft to edit this runbook.'}
              </Text>
            )}
            {history && !editing && (
              <ul>
                {history.map((version) => (
                  <li key={version.version}>
                    <Button
                      variant="text"
                      disabled={locked || version.version === view.version}
                      onClick={() => openRun(view.run_id, version.version)}
                    >
                      Version {version.version}<Separator />{version.review_status}
                    </Button>
                    <p>
                      {formatDate(version.saved)}<Separator />{version.saved_by}<Separator />
                      {version.changes.join(', ')}
                      {version.note && <><Separator />{version.note}</>}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          {editing ? (
            <RunbookEditor
              key={`${view.run_id}-${view.version}`}
              view={view}
              busy={locked}
              field={errorField}
              onChange={() => setDirty(true)}
              onCancel={() => {
                if (abandonEdits()) {
                  setError(null)
                  focusStage()
                }
              }}
              onSave={(book, note) => save({ runbook: book, note })}
            />
          ) : (
            <RunbookViewer book={view.runbook} />
          )}
        </>
      ) : (
        <Card>
          <Heading as="h2" ref={stage} tabIndex={-1}>
            Saved runbooks
          </Heading>
          {activeRun && (
            <Button
              variant="secondary"
              disabled={locked}
              onClick={() => {
                setError(null)
                setJobState('checking')
                setParams({ run: activeRun })
                focusStage()
              }}
            >
              Resume generation
            </Button>
          )}
          {library === null ? (
            <>
              {!error && <p>Loading runbooks…</p>}
              <Button
                variant="secondary"
                aria-disabled={locked || undefined}
                onClick={() =>
                  !locked && void perform('Loading runbooks…', async (signal) => {
                    const result = await runbookRequest('list', {}, signal)
                    signal.throwIfAborted()
                    setLibrary(result.runbooks)
                  })
                }
              >
                Reload runbooks
              </Button>
            </>
          ) : library.length === 0 ? (
            <p>No saved runbooks.</p>
          ) : (
            <div
              className="table-scroll"
              role="region"
              aria-label="Saved runbooks"
              tabIndex={0}
            >
              <table>
                <thead>
                  <tr>
                    <th scope="col">Title</th>
                    <th scope="col">Division</th>
                    <th scope="col">Process</th>
                    <th scope="col">Status</th>
                    <th scope="col">Version</th>
                    <th scope="col">Updated (CT)</th>
                  </tr>
                </thead>
                <tbody>
                  {library.map((item) => {
                    const group = catalogLabels?.divisions.find(
                      (division) => division.code === item.division,
                    )
                    const process = group?.processes.find(
                      (process) => process.id === item.process,
                    )
                    return (
                      <tr key={item.run_id}>
                        <td>
                          <Button
                            variant="text"
                            disabled={locked}
                            onClick={() => openRun(item.run_id)}
                          >
                            {item.title}
                          </Button>
                        </td>
                        <td>{group?.label || item.division || 'Not specified'}</td>
                        <td>{process?.title || item.process || 'Not specified'}</td>
                        <td>
                          <Badge tone={item.review_status}>{item.review_status}</Badge>
                        </td>
                        <td>{item.current_version}</td>
                        <td>{formatDate(item.updated)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </>
  )
}
