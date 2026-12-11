import { Button, Card, Heading, Input, Text, Textarea } from './ui'
import { useEffect, useRef, useState } from 'react'
import type { Runbook, RunView } from '../runbook-api'
import Separator from './Separator'

function editablePayload(book: Runbook, editable: RunView['editable']) {
  return {
    ...(editable.purpose && { purpose: book.purpose }),
    ...(editable.prerequisites && { prerequisites: book.prerequisites }),
    steps: book.steps.map(
      ({ id, title, actor, timing, action, required_by }) =>
        id
          ? { id, title, actor, timing, action, required_by }
          : { title, actor, timing, action },
    ),
    forms: book.forms.map(({ name, completed_by, note }) => ({
      name,
      completed_by,
      note: note || '',
    })),
    ...(editable.unsettled && {
      unsettled: book.unsettled
        .filter((gap) => gap.kind !== 'law_only')
        .map(({ text, why }) => ({ text, why })),
    }),
  }
}

type Props = {
  view: RunView
  busy: boolean
  field?: string
  onChange: () => void
  onCancel: () => void
  onSave: (payload: ReturnType<typeof editablePayload>, note: string) => void
}

export default function RunbookEditor({
  view,
  busy,
  field,
  onChange,
  onCancel,
  onSave,
}: Props) {
  const [book, setBook] = useState(() => structuredClone(view.runbook))
  const [note, setNote] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    heading.current?.focus()
  }, [])
  const { editable } = view
  const limits = editable.limits
  function change(update: (draft: Runbook) => void) {
    const draft = structuredClone(book)
    update(draft)
    setBook(draft)
    onChange()
  }
  // Keep keyboard focus after removing an item.
  function focusAfterRemoval(fieldId: (index: number) => string, index: number, remaining: number, heading: string) {
    requestAnimationFrame(() =>
      document.getElementById(remaining ? fieldId(Math.min(index, remaining - 1)) : heading)?.focus(),
    )
  }
  function input(
    path: string,
    label: string,
    value: string,
    max: number,
    update: (value: string) => void,
    multiline = false,
    readOnly = false,
  ) {
    const props = {
      id: `runbook-field-${path}`,
      value,
      maxLength: max,
      readOnly,
      'data-field': path,
      'aria-invalid': field === path || undefined,
      'aria-describedby': field === path ? 'runbook-error' : undefined,
      onChange: (
        event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>,
      ) => update(event.target.value),
    }
    return (
      <div key={path}>
        <label htmlFor={props.id}>{label}</label>
        {multiline ? <Textarea {...props} /> : <Input {...props} />}
      </div>
    )
  }
  function move(index: number, offset: number) {
    change((draft) => {
      const [step] = draft.steps.splice(index, 1)
      draft.steps.splice(index + offset, 0, step)
    })
    requestAnimationFrame(() =>
      document
        .getElementById(`runbook-field-steps[${index + offset}].title`)
        ?.focus(),
    )
  }
  return (
    <Card
      as="form"
      onSubmit={(event) => {
        event.preventDefault()
        if (!busy) onSave(editablePayload(book, editable), note.trim())
      }}
    >
      <Heading as="h2" ref={heading} tabIndex={-1}>Edit runbook</Heading>
      <Text tone="muted">Use formal third-person wording.</Text>
      <fieldset disabled={busy}>
        {input(
          'purpose',
          'Purpose',
          book.purpose,
          limits.purpose,
          (value) =>
            change((draft) => {
              draft.purpose = value
            }),
          true,
          !editable.purpose,
        )}
        <Heading as="h3" id="edit-prerequisites" tabIndex={-1}>Prerequisites</Heading>
        {book.prerequisites.map((value, index) => (
          <div key={index}>
            {input(
              `prerequisites[${index}]`,
              `Prerequisite ${index + 1}`,
              value,
              limits.prerequisite,
              (next) =>
                change((draft) => {
                  draft.prerequisites[index] = next
                }),
              false,
              !editable.prerequisites,
            )}
            {editable.prerequisites && (
              <Button
                type="button"
                variant="text"
                onClick={() => {
                  change((draft) => {
                    draft.prerequisites.splice(index, 1)
                  })
                  focusAfterRemoval((i) => `runbook-field-prerequisites[${i}]`, index,
                    book.prerequisites.length - 1, 'edit-prerequisites')
                }}
              >
                Remove prerequisite {index + 1}
              </Button>
            )}
          </div>
        ))}
        {editable.prerequisites && (
          <Button
            type="button"
            variant="secondary"
            disabled={book.prerequisites.length >= limits.prerequisites}
            onClick={() => {
              change((draft) => {
                draft.prerequisites.push('')
              })
              requestAnimationFrame(() =>
                document.getElementById(`runbook-field-prerequisites[${book.prerequisites.length}]`)?.focus(),
              )
            }}
          >
            Add prerequisite
          </Button>
        )}
        <Heading as="h3" id="edit-procedure" tabIndex={-1}>Procedure</Heading>
        {book.steps.map((step, index) => {
          const law = step.law_only || step.origin === 'law'
          const allowed = law
            ? editable.steps.law
            : editable.steps[step.origin ?? 'manual']
          const path = `steps[${index}]`
          return (
            <fieldset
              className="document-section"
              key={step.id ?? `new-${index}`}
              data-field={path}
              tabIndex={-1}
            >
              <legend>
                Step {index + 1}
                {law
                  ? <><Separator />Required by law</>
                  : step.origin === 'staff'
                    ? <><Separator />Added by staff</>
                    : ''}
              </legend>
              {(['title', 'actor', 'timing', 'action'] as const).map(
                (key, position) =>
                  input(
                    `${path}.${key}`,
                    ['Title', 'Performed by', 'Timing', 'Action'][position],
                    step[key],
                    limits[key],
                    (value) =>
                      change((draft) => {
                        draft.steps[index][key] = value
                      }),
                    key === 'action',
                    !allowed.includes(key),
                  ),
              )}
              {step.quote && <blockquote>{step.quote}</blockquote>}
              {step.required_by?.map((requirement, i) => (
                <div
                  key={i}
                  data-field={`${path}.required_by[${i}]`}
                  tabIndex={-1}
                >
                  <p>
                    <strong>
                      {requirement.citation} {requirement.pinpoint}
                    </strong>{' '}
                    · {requirement.text}
                  </p>
                  <blockquote>{requirement.quote}</blockquote>
                  {input(
                    `${path}.required_by[${i}].note`,
                    'Staff note on requirement',
                    requirement.note || '',
                    limits.note,
                    (value) =>
                      change((draft) => {
                        draft.steps[index].required_by![i].note = value
                      }),
                    false,
                    !editable.steps.requirement.includes('note'),
                  )}
                </div>
              ))}
              <div className="actions">
                <Button
                  variant="secondary"
                  type="button"
                  aria-label={`Move step ${index + 1} up`}
                  disabled={!editable.steps.reorder || index === 0}
                  onClick={() => move(index, -1)}
                >
                  Up
                </Button>
                <Button
                  variant="secondary"
                  type="button"
                  aria-label={`Move step ${index + 1} down`}
                  disabled={
                    !editable.steps.reorder || index === book.steps.length - 1
                  }
                  onClick={() => move(index, 1)}
                >
                  Down
                </Button>
                {!law && editable.steps.remove && (
                  <Button
                    variant="secondary"
                    type="button"
                    onClick={() => {
                      if (
                        !step.required_by?.length ||
                        window.confirm(
                          'Remove this step? Its requirements will remain as law-only steps.',
                        )
                      ) {
                        change((draft) => {
                          draft.steps.splice(index, 1)
                        })
                        focusAfterRemoval((i) => `runbook-field-steps[${i}].title`, index,
                          book.steps.length - 1, 'edit-procedure')
                      }
                    }}
                  >
                    Remove step {index + 1}
                  </Button>
                )}
              </div>
            </fieldset>
          )
        })}
        {editable.steps.add && (
          <Button
            variant="secondary"
            type="button"
            disabled={book.steps.length >= limits.steps}
            onClick={() => {
              change((draft) => {
                draft.steps.push({
                  title: '',
                  actor: '',
                  timing: '',
                  action: '',
                  origin: 'staff',
                })
              })
              requestAnimationFrame(() =>
                document
                  .getElementById(
                    `runbook-field-steps[${book.steps.length}].title`,
                  )
                  ?.focus(),
              )
            }}
          >
            Add step
          </Button>
        )}
        {!!book.forms.length && <Heading as="h3">Forms</Heading>}
        {book.forms.map((form, index) => (
          <fieldset
            key={form.name}
            data-field={`forms[${index}]`}
            tabIndex={-1}
          >
            <legend>{form.name}</legend>
            {input(
              `forms[${index}].completed_by`,
              'Completed by',
              form.completed_by,
              limits.actor,
              (value) =>
                change((draft) => {
                  draft.forms[index].completed_by = value
                }),
              false,
              !editable.forms.includes('completed_by'),
            )}
            {input(
              `forms[${index}].note`,
              'Staff note',
              form.note || '',
              limits.note,
              (value) =>
                change((draft) => {
                  draft.forms[index].note = value
                }),
              false,
              !editable.forms.includes('note'),
            )}
          </fieldset>
        ))}
        <Heading as="h3" id="edit-unresolved" tabIndex={-1}>Unresolved items</Heading>
        {book.unsettled
          .filter((gap) => gap.kind === 'law_only')
          .map((gap, index) => (
            <p key={index}>
              {gap.text} {gap.why}
            </p>
          ))}
        {book.unsettled
          .filter((gap) => gap.kind !== 'law_only')
          .map((gap, index) => {
            const actualIndex = book.unsettled.indexOf(gap)
            return (
              <fieldset
                key={index}
                data-field={`unsettled[${index}]`}
                tabIndex={-1}
              >
                <legend>Item {index + 1}</legend>
                {input(
                  `unsettled[${index}].text`,
                  'Item',
                  gap.text,
                  limits.gap_text,
                  (value) =>
                    change((draft) => {
                      draft.unsettled[actualIndex].text = value
                    }),
                  true,
                  !editable.unsettled,
                )}
                {input(
                  `unsettled[${index}].why`,
                  'Why it matters',
                  gap.why,
                  limits.gap_why,
                  (value) =>
                    change((draft) => {
                      draft.unsettled[actualIndex].why = value
                    }),
                  false,
                  !editable.unsettled,
                )}
                {editable.unsettled && (
                  <Button
                    variant="text"
                    type="button"
                    onClick={() => {
                      change((draft) => {
                        draft.unsettled.splice(actualIndex, 1)
                      })
                      focusAfterRemoval((i) => `runbook-field-unsettled[${i}].text`, index,
                        book.unsettled.filter((item) => item.kind !== 'law_only').length - 1, 'edit-unresolved')
                    }}
                  >
                    Remove item {index + 1}
                  </Button>
                )}
              </fieldset>
            )
          })}
        {editable.unsettled && (
          <Button
            variant="secondary"
            type="button"
            disabled={
              book.unsettled.filter((gap) => gap.kind !== 'law_only').length >=
              limits.gaps
            }
            onClick={() =>
              change((draft) => {
                draft.unsettled.push({ text: '', why: '' })
              })
            }
          >
            Add unresolved item
          </Button>
        )}
        {input('note', 'Change note (optional)', note, 300, (value) => {
          setNote(value)
          onChange()
        })}
        <div className="actions">
          <Button type="submit">Save new version</Button>
          <Button variant="secondary" type="button" onClick={onCancel}>
            Cancel editing
          </Button>
        </div>
      </fieldset>
    </Card>
  )
}
