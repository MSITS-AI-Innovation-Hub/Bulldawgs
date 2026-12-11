import { Badge, Card, Heading, Text } from './ui'
import type { Runbook } from '../runbook-api'
import { readableSourceUrl } from '../citation-display'

export default function RunbookViewer({ book }: { book: Runbook }) {
  return (
    <Card as="article" className="runbook-view">
      <Heading as="h2">{book.title}</Heading>
      <Text tone="notice">{book.notice}</Text>
      <Heading as="h3">Purpose</Heading>
      <p>{book.purpose}</p>
      {!!book.details.length && (
        <dl>
          {book.details.map((detail, index) => (
            <div key={index}>
              <dt>{detail.name}</dt>
              <dd>{detail.value}</dd>
            </div>
          ))}
        </dl>
      )}
      <Heading as="h3">Prerequisites</Heading>
      {book.prerequisites.length ? (
        <ul>
          {book.prerequisites.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </ul>
      ) : (
        <p>No prerequisites stated.</p>
      )}
      <Heading as="h3">Procedure</Heading>
      <ol>
        {book.steps.map((step, index) => (
          <li className="document-section" key={step.id ?? index}>
            <Heading as="h4">{step.title}</Heading>
            {step.law_only && (
              <Badge>{step.label || 'Required by law'}</Badge>
            )}
            {step.origin === 'staff' ? (
              <Badge>Added by staff</Badge>
            ) : (
              step.edited && <Badge>Edited by staff</Badge>
            )}
            <dl>
              <dt>Performed by</dt>
              <dd>{step.actor}</dd>
              <dt>Timing</dt>
              <dd>{step.timing}</dd>
            </dl>
            {!step.law_only && <p className="preserve">{step.action}</p>}
            {(step.quote || !!step.required_by?.length) && (
              <details>
                <summary>Sources and requirements</summary>
                {step.quote && <blockquote>{step.quote}</blockquote>}
                {step.source && <p>{step.source}</p>}
                {step.required_by?.map((requirement, i) => (
                  <div key={i}>
                    <strong>
                      {requirement.citation} {requirement.pinpoint}
                    </strong>
                    <p>{requirement.text}</p>
                    <blockquote>{requirement.quote}</blockquote>
                    {requirement.note && <p>Staff note: {requirement.note}</p>}
                  </div>
                ))}
              </details>
            )}
          </li>
        ))}
      </ol>
      <Heading as="h3">Forms</Heading>
      {book.forms.length ? (
        <ul>
          {book.forms.map((form) => (
            <li key={form.name}>
              <strong>{form.name}</strong>
              <p>
                {form.completed_by} · Steps {form.steps.join(', ')} ·{' '}
                {form.status}
              </p>
              {!!form.known.length && <p>{form.known.join(' · ')}</p>}
              {form.note && <p>Staff note: {form.note}</p>}
            </li>
          ))}
        </ul>
      ) : (
        <p>No forms named.</p>
      )}
      <Heading as="h3">Unresolved items</Heading>
      {book.unsettled.length ? (
        <ul>
          {book.unsettled.map((gap, index) => (
            <li key={index}>
              {gap.text} {gap.why}
            </li>
          ))}
        </ul>
      ) : (
        <p>No unresolved items identified.</p>
      )}
      <Heading as="h3">References</Heading>
      <ul>
        {book.references.laws.map((law, index) => (
          <li key={index}>
            {law.url?.startsWith('https://') ? (
              <a href={readableSourceUrl({ url: law.url || null, label: law.citation }) || undefined} target="_blank" rel="noreferrer">
                {law.citation}
              </a>
            ) : (
              law.citation
            )}
            {law.kind && ` · ${law.kind}`}
            {law.edition && ` · Recorded edition: ${law.edition}`}
          </li>
        ))}
        <li>{book.references.basis}</li>
      </ul>
    </Card>
  )
}
