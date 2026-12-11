import { Button } from './ui'
import type { Citation } from '../types'
import { citationNumber } from '../citation-display'

type Item = { text: string; value?: number }
type Block = { kind: 'paragraph' | 'ordered' | 'unordered'; alphabetic: boolean; items: Item[] }

function blocksFor(answer: string) {
  // Older answers may put a labelled list on one line.
  const inlineItems = answer.match(/(?::\s*|;\s*(?:and\s+)?)\([a-z]\)\s+/gi)
  const text = inlineItems && inlineItems.length > 1
    ? answer.replace(/(:\s*|;\s*(?:and\s+)?)\(([a-z])\)\s+/gi,
      (_, separator: string, letter: string) => `${separator.startsWith(':') ? ':' : ''}\n(${letter}) `)
    : answer
  const blocks: Block[] = []
  let current: Block | undefined
  for (const line of text.split('\n')) {
    if (!line.trim()) continue
    const match = /^\s*(?:([-*•])|(\d+)[.)]|\(([a-z])\)|([a-z])[.)])\s+(.+)$/i.exec(line)
    if (!match) {
      blocks.push({ kind: 'paragraph', alphabetic: false, items: [{ text: line }] })
      current = undefined
      continue
    }
    const kind = match[1] ? 'unordered' : 'ordered'
    const letter = match[3] || match[4]
    const alphabetic = !!letter
    if (!current || current.kind !== kind || current.alphabetic !== alphabetic) {
      current = { kind, alphabetic, items: [] }
      blocks.push(current)
    }
    current.items.push({ text: match[5], value: match[2] ? Number(match[2])
      : letter ? letter.toLowerCase().charCodeAt(0) - 96 : undefined })
  }
  return blocks
}

export default function AnswerText({ answer, citations, prefix }: {
  answer: string; citations: Citation[]; prefix: string
}) {
  function cited(text: string) {
    return text.split(/(\[S\d+\])/g).map((part, index) => {
      const source = citations.find((item) => `[${item.id}]` === part)
      if (!source) return part
      const number = citationNumber(source.id)
      return <Button type="button" variant="text" key={index} aria-label={`[${number}] Source ${number}: ${source.label}`} onClick={() => {
        const target = document.getElementById(`${prefix}-${source.id}`)
        const details = target?.closest('details.response-sources')
        if (details instanceof HTMLDetailsElement) details.open = true
        target?.focus()
      }}>[{number}]</Button>
    })
  }
  function inline(text: string) {
    return text
      .split(/(?<![\\*])\*\*(?!\*)(?=\S)([^*\n]+?)(?<=\S)(?<!\\)\*\*(?!\*)/g)
      .map((part, index) =>
        index % 2 === 0 ? cited(part) : <strong key={index}>{cited(part)}</strong>,
      )
  }
  return <div className="chat-answer">{blocksFor(answer).map((block, index) => {
    if (block.kind === 'paragraph') return <p className="preserve" key={index}>{inline(block.items[0].text)}</p>
    const items = block.items.map((item, itemIndex) =>
      <li key={itemIndex} value={item.value}>{inline(item.text)}</li>)
    return block.kind === 'unordered' ? <ul key={index}>{items}</ul>
      : <ol key={index} type={block.alphabetic ? 'a' : '1'}>{items}</ol>
  })}</div>
}
