import { Badge, Button } from './ui'
import { useState } from 'react'
import type { Citation } from '../types'
import { citationNumber, visibleReviewNotes, readableSourceUrl } from '../citation-display'

// Older review notes may include a storage path.
function reviewNote(text: string) {
  return text
    .replace(/s3:\/\/[^\s/]+\/content\/sources\/([^\r\n]*?\.(?:docx|pdf))(?=\s|$)/gi, '$1')
    .replace(/s3:\/\/[^\s<>"']+/gi, 'internal source document')
}

function RetrievedPassage({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false)
  const long = text.length > 450
  const boundary = text.lastIndexOf(' ', 450)
  const preview = text.slice(0, boundary > 225 ? boundary : 450)
  return <div>
    <small>Retrieved passage — not a selected quotation</small>
    <p className="preserve">{long && !expanded ? `${preview}…` : text}</p>
    {long && <Button type="button" variant="text" aria-expanded={expanded}
      onClick={() => setExpanded(!expanded)}>
      {expanded ? 'Show less' : 'Show full retrieved passage'}
    </Button>}
  </div>
}

export default function Sources({
  citations,
  prefix = 'source',
  showReviewNotes = true,
}: {
  citations: Citation[]
  prefix?: string
  showReviewNotes?: boolean
}) {
  return (
    <ul className="sources">
      {citations.map((source) => (
        <li key={source.id} id={`${prefix}-${source.id}`} tabIndex={-1}>
          <strong>
            [{citationNumber(source.id)}] {source.label}
          </strong>
          <Badge>
            {source.type === 'manual' ? 'Manual' : 'Authority'}
          </Badge>
          {source.quotes?.length ? (
            source.quotes.map((quote, index) => (
              <blockquote className="preserve" key={index}>{quote}</blockquote>
            ))
          ) : <RetrievedPassage key={source.excerpt} text={source.excerpt} />}
          {showReviewNotes && visibleReviewNotes(source.review_notes) && (
            <p className="source-warning">
              <strong>Source note:</strong> {reviewNote(visibleReviewNotes(source.review_notes))}
            </p>
          )}
          {source.metadata?.edition_as_displayed && (
            <p>Recorded edition: {source.metadata.edition_as_displayed}</p>
          )}
          {source.metadata?.retrieved_at_recorded && (
            <p>Source retrieved: {source.metadata.retrieved_at_recorded.match(/^\d{4}-\d{2}-\d{2}/)?.[0] || 'Date unavailable'}</p>
          )}
          {source.metadata?.currency_status && (
            <p>{/not_certified_current|snapshot_recorded/.test(source.metadata.currency_status)
              ? 'Updates since this copy was collected have not been verified.'
              : 'Check the original source for the latest version.'}</p>
          )}
          {source.url?.startsWith('https://') && (
            <a href={readableSourceUrl(source) || undefined} target="_blank" rel="noreferrer">
              Open original source
            </a>
          )}
        </li>
      ))}
    </ul>
  )
}
