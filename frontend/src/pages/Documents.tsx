import { Badge, Button, Card, Heading, Input, Select, Text, Textarea } from '../components/ui'
import { useEffect, useRef, useState } from 'react'
import { useBlocker } from 'react-router-dom'
import { createDocumentService, templates } from '../mock'
import { useSession } from '../session'
import { divisions } from '../types'
import type { Draft, Division } from '../types'
import Sources from '../components/Sources'

export default function Documents() {
  const { drafts, setDrafts, dirty, setDirty } = useSession()
  const active = useRef(true)
  useEffect(() => {
    active.current = true
    return () => {
      active.current = false
    }
  }, [])
  function service() {
    return createDocumentService(
      () => drafts,
      (next) => {
        if (active.current) setDrafts(next)
      },
    )
  }
  const [selected, setSelected] = useState<string | undefined>(
    drafts[0]?.document_id,
  )
  const [filter, setFilter] = useState<Division>('all')
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const titleRef = useRef<HTMLHeadingElement>(null)
  const editor = useRef<HTMLTextAreaElement>(null)
  const formTitle = useRef<HTMLInputElement>(null)
  const draft = drafts.find((d) => d.document_id === selected)
  // Block navigation while an editor has unsaved changes.
  const blocker = useBlocker(dirty)
  useEffect(() => {
    if (blocker.state === 'blocked') {
      if (window.confirm('Discard unsaved section edits?')) {
        setDirty(false)
        blocker.proceed()
      } else blocker.reset()
    }
  }, [blocker, setDirty])
  useEffect(() => () => setDirty(false), [setDirty])
  useEffect(() => {
    if (editing) editor.current?.focus()
  }, [editing])
  useEffect(() => {
    if (creating) formTitle.current?.focus()
  }, [creating])
  const discard = () =>
    !dirty || window.confirm('Discard unsaved section edits?')
  function select(id: string) {
    if (!discard()) return
    setEditing(null)
    setDirty(false)
    setSelected(id)
    setCreating(false)
    setMessage('')
    setTimeout(() => titleRef.current?.focus(), 0)
  }
  async function perform(action: () => Promise<void>, success: string) {
    setBusy(true)
    setError('')
    try {
      await action()
      if (active.current) setMessage(success)
    } catch {
      if (active.current)
        setError(
          'The local operation failed. Your saved draft is unchanged; try again.',
        )
    } finally {
      if (active.current) setBusy(false)
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <Heading as="h1">Document review</Heading>
        </div>
        <Button
          disabled={busy}
          onClick={() => {
            if (discard()) {
              setEditing(null)
              setDirty(false)
              setCreating(true)
            }
          }}
        >
          New document
        </Button>
      </div>

      <p role="status">{message}</p>
      {error && (
        <Text role="alert" tone="error">
          {error}
        </Text>
      )}
      {creating && (
        <Card className="new-document" aria-labelledby="new-title">
          <Heading as="h2" id="new-title">New document</Heading>
          <form
            onSubmit={(event) => {
              event.preventDefault()
              const data = new FormData(event.currentTarget)
              const title = String(data.get('title')).trim(),
                request = String(data.get('request')).trim()
              if (!title || !request) {
                setError('Enter a title and task description.')
                return
              }
              void perform(async () => {
                const result = await service().create(
                  data.get('template') as keyof typeof templates,
                  title,
                  data.get('division') as Draft['division'],
                  request,
                )
                setFilter('all')
                setSelected(result.document_id)
                setCreating(false)
                setTimeout(() => titleRef.current?.focus(), 0)
              }, 'Draft created.')
            }}
          >
            <div className="form-row">
              <div>
                <label htmlFor="new-template">Template</label>
                <Select id="new-template" name="template">
                  {Object.entries(templates).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label htmlFor="new-division">Division</label>
                <Select id="new-division" name="division">
                  {Object.entries(divisions)
                    .filter(([id]) => id !== 'all')
                    .map(([id, label]) => (
                      <option key={id} value={id}>
                        {label}
                      </option>
                    ))}
                </Select>
              </div>
            </div>
            <label htmlFor="new-name">Document title</label>
            <Input
              ref={formTitle}
              id="new-name"
              name="title"
              required
              maxLength={150}
            />
            <label htmlFor="new-request">Describe the task</label>
            <Textarea
              id="new-request"
              name="request"
              required
              maxLength={2000}
            />
            <div className="actions">
              <Button disabled={busy} type="submit">
                {busy ? 'Creating…' : 'Create draft'}
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => {
                  setCreating(false)
                  setTimeout(() => titleRef.current?.focus(), 0)
                }}
              >
                Cancel creation
              </Button>
            </div>
          </form>
        </Card>
      )}
      <Card className="draft-list" aria-labelledby="drafts-title">
        <div className="list-heading">
          <Heading as="h2" id="drafts-title">Draft library</Heading>
          <div>
            <label htmlFor="draft-filter">Filter by division</label>
            <Select
              id="draft-filter"
              value={filter}
              disabled={busy}
              onChange={(e) => {
                if (discard()) {
                  setFilter(e.target.value as Division)
                  setEditing(null)
                  setDirty(false)
                  setSelected(undefined)
                }
              }}
            >
              {Object.entries(divisions).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <div
          className="table-scroll"
          role="region"
          aria-label="Draft library table"
          tabIndex={0}
        >
          <table>
            <caption className="sr-only">
              Synthetic drafts available in this session
            </caption>
            <thead>
              <tr>
                <th scope="col">Title</th>
                <th scope="col">Division</th>
                <th scope="col">Template</th>
                <th scope="col">Status</th>
                <th scope="col">Last updated</th>
              </tr>
            </thead>
            <tbody>
              {drafts
                .filter((d) => filter === 'all' || d.division === filter)
                .map((d) => (
                  <tr
                    key={d.document_id}
                    className={selected === d.document_id ? 'selected' : ''}
                  >
                    <td>
                      <Button
                        variant="text"
                        disabled={busy}
                        aria-pressed={selected === d.document_id}
                        onClick={() => select(d.document_id)}
                      >
                        {d.title}
                      </Button>
                    </td>
                    <td>{divisions[d.division]}</td>
                    <td>
                      {templates[d.template_id as keyof typeof templates]}
                    </td>
                    <td>
                      <Badge tone={d.status === 'Draft' ? 'draft' : 'reviewed'}>{d.status}</Badge>
                    </td>
                    <td>
                      <time dateTime={d.updated_at}>
                        {new Date(d.updated_at).toLocaleString('en-US', {
                          timeZone: 'America/Chicago',
                          dateStyle: 'short',
                          timeStyle: 'short',
                        })}{' '}
                        CT
                      </time>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
        {!drafts.some((d) => filter === 'all' || d.division === filter) && (
          <p>No drafts match this division.</p>
        )}
      </Card>
      {draft ? (
        <div className="review-layout">
          <Card className="draft-view" aria-labelledby="draft-title">
            <p className="eyebrow">
              {divisions[draft.division]} · {draft.status}
            </p>
            <Heading as="h2" ref={titleRef} tabIndex={-1} id="draft-title">
              {draft.title}
            </Heading>

            <div className="actions">
              <Button
                variant="secondary"
                disabled={busy || !!editing || draft.status === 'In review'}
                onClick={() =>
                  void perform(
                    () => service().updateStatus(draft.document_id),
                    'Draft marked In review. This is not approval.',
                  )
                }
              >
                Mark In review
              </Button>
              <Button
                disabled={busy || !!editing}
                onClick={() =>
                  void perform(async () => {
                    const { exportWord } = await import('../export')
                    await exportWord(draft)
                  }, 'Word file downloaded.')
                }
              >
                Export to Word
              </Button>
            </div>
            {editing && (
              <Text tone="notice">
                Save or cancel section edits before exporting or changing review
                status.
              </Text>
            )}
            {draft.sections.map((section) => (
              <section
                className="document-section"
                key={section.id}
                aria-labelledby={`heading-${section.id}`}
              >
                <Heading as="h3" id={`heading-${section.id}`} tabIndex={-1}>
                  {section.heading}
                </Heading>
                {section.edited && (
                  <Badge>Edited — review required</Badge>
                )}
                {editing === section.id ? (
                  <form
                    onSubmit={(event) => {
                      event.preventDefault()
                      if (!text.trim()) {
                        setError(
                          'Section text cannot be empty. Use a visible placeholder for missing content.',
                        )
                        return
                      }
                      void perform(async () => {
                        await service().updateSection(
                          draft.document_id,
                          section.id,
                          text,
                        )
                        setEditing(null)
                        setDirty(false)
                        setTimeout(
                          () =>
                            document
                              .getElementById(`edit-${section.id}`)
                              ?.focus(),
                          0,
                        )
                      }, 'Section saved and flagged for review.')
                    }}
                  >
                    <label htmlFor="section-editor">
                      Edit {section.heading}
                    </label>
                    <Textarea
                      ref={editor}
                      id="section-editor"
                      value={text}
                      onChange={(e) => {
                        setText(e.target.value)
                        setDirty(e.target.value !== section.text)
                      }}
                    />
                    <div className="actions">
                      <Button disabled={busy} type="submit">
                        Save section
                      </Button>
                      <Button
                        variant="secondary"
                        disabled={busy}
                        type="button"
                        onClick={() => {
                          if (discard()) {
                            setEditing(null)
                            setDirty(false)
                            setTimeout(
                              () =>
                                document
                                  .getElementById(`edit-${section.id}`)
                                  ?.focus(),
                              0,
                            )
                          }
                        }}
                      >
                        Cancel editing
                      </Button>
                    </div>
                  </form>
                ) : (
                  <>
                    <p className="preserve">{section.text}</p>
                    <Button
                      variant="text"
                      aria-label={`Edit ${section.heading}`}
                      id={`edit-${section.id}`}
                      disabled={busy || !!editing}
                      onClick={() => {
                        setText(section.text)
                        setEditing(section.id)
                      }}
                    >
                      Edit
                    </Button>
                  </>
                )}
                {!!section.sources.length && (
                  <>
                    <details>
                      <summary>Sources</summary>
                      <Sources citations={section.sources} />
                    </details>
                  </>
                )}
              </section>
            ))}
          </Card>
          <Card as="aside" className="flags" aria-labelledby="flags-title">
            <Heading as="h2" id="flags-title">Review flags</Heading>
            <p>{draft.flags.filter((f) => !f.resolved).length} unresolved</p>
            <ul>
              {draft.flags.map((flag) => (
                <li key={flag.id}>
                  <Badge>
                    {flag.resolved ? 'Resolved' : flag.type}
                  </Badge>
                  <a
                    href={`#heading-${flag.section_id}`}
                    onClick={(e) => {
                      e.preventDefault()
                      const heading = document.getElementById(
                        `heading-${flag.section_id}`,
                      )
                      heading?.focus()
                      heading?.scrollIntoView({ block: 'center' })
                    }}
                  >
                    {flag.message}
                  </a>
                  <Button
                    variant="secondary"
                    disabled={busy}
                    onClick={() =>
                      void perform(
                        () =>
                          service().resolveFlag(
                            draft.document_id,
                            flag.id,
                            !flag.resolved,
                          ),
                        flag.resolved
                          ? 'Flag reopened.'
                          : 'Flag resolved. Final approval is still required.',
                      )
                    }
                  >
                    {flag.resolved ? 'Reopen' : 'Resolve'}
                    <span className="sr-only">: {flag.message}</span>
                  </Button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      ) : (
        <p>Select a draft to review its sections and flags.</p>
      )}
    </>
  )
}
