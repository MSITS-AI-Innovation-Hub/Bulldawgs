import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import AnswerText from './AnswerText'
import Sources from './Sources'
import { source } from '../mock'

it('renders legal requirements as a list and opens the matching citation', async () => {
  const user = userEvent.setup()
  const { container } = render(<><AnswerText answer={'The recipient must:\n\n(a) Establish controls. [S1]\n\n(b) Monitor compliance. [S1]'} citations={[source]} prefix="turn-1" />
    <details className="response-sources"><summary>Sources</summary><Sources citations={[source]} prefix="turn-1" /></details></>)
  const list = within(container.querySelector('.chat-answer') as HTMLElement).getByRole('list')
  expect(within(list).getAllByRole('listitem')).toHaveLength(2)
  expect(list).toHaveAttribute('type', 'a')
  await user.click(within(list).getAllByRole('button', { name: /^\[1\] Source 1:/ })[0])
  expect(screen.getByText(source.excerpt)).toBeVisible()
})

it('formats saved inline statutory lists without turning ordinary paragraphs into lists', () => {
  const { rerender } = render(<AnswerText answer="The recipient must: (a) Establish controls; (b) Monitor compliance; and (c) Report findings." citations={[]} prefix="old" />)
  expect(screen.getAllByRole('listitem')).toHaveLength(3)
  rerender(<AnswerText answer={'First paragraph.\n\nSecond paragraph; a plain statement.'} citations={[]} prefix="plain" />)
  expect(screen.queryByRole('list')).not.toBeInTheDocument()
  expect(screen.getByText('Second paragraph; a plain statement.')).toBeInTheDocument()
})

it('renders bold text in paragraphs and list items while preserving citations', async () => {
  const user = userEvent.setup()
  const title = 'State Agencies Subject to Internal Audit (State Code Ann. §10-20-7)'
  const { container } = render(<>
    <AnswerText answer={`**${title}**\n- **Establish controls. [S1]**`} citations={[source]} prefix="bold" />
    <details className="response-sources"><summary>Sources</summary><Sources citations={[source]} prefix="bold" /></details>
  </>)
  expect(screen.getByText(title).tagName).toBe('STRONG')
  const answer = within(container.querySelector('.chat-answer') as HTMLElement)
  const citation = within(answer.getByRole('listitem')).getByRole('button', { name: /^\[1\] Source 1:/ })
  expect(citation.closest('strong')).toHaveTextContent('Establish controls.')
  await user.click(citation)
  expect(screen.getByText(source.excerpt)).toBeVisible()
})

it('keeps unmatched markers and raw HTML visible as text', () => {
  const { container } = render(
    <AnswerText answer={'**unfinished\n**<script>sample</script>**'} citations={[]} prefix="literal" />,
  )
  expect(screen.getByText('**unfinished')).toBeVisible()
  expect(screen.getByText('<script>sample</script>').tagName).toBe('STRONG')
  expect(container.querySelector('script')).toBeNull()
})
