import { useState } from 'react'
import {
  Badge, Button, Card, Heading, Input, Select, Text, Textarea,
} from '../components/ui'
import './DesignSystem.css'

const colors = [
  ['Navy', '--navy'],
  ['Teal', '--teal'],
  ['Gold', '--gold'],
  ['Text', '--ink'],
  ['Muted text', '--muted'],
  ['Disabled surface', '--disabled-surface'],
  ['Draft tint', '--draft-surface'],
  ['Reviewed tint', '--reviewed-surface'],
  ['Final tint', '--final-surface'],
  ['Error', '--error'],
  ['Canvas', '--canvas'],
  ['Surface', '--surface'],
  ['Border', '--border'],
  ['Input border', '--control-border'],
] as const

export default function DesignSystem() {
  const [preview, setPreview] = useState('')
  return (
    <div className="design-system">
      <Heading as="h1">Design system</Heading>
      <div className="design-grid">
        <Card aria-labelledby="design-controls">
          <Heading as="h2" id="design-controls">Form controls and buttons</Heading>
          <form
            onSubmit={(event) => {
              event.preventDefault()
              setPreview('Sample form submitted locally.')
            }}
            onReset={() => setPreview('')}
          >
            <label htmlFor="design-name">Runbook name</label>
            <Input id="design-name" required />
            <label htmlFor="design-division">Division</label>
            <Select id="design-division">
              <option>Program Evaluation</option>
              <option>Internal Audit</option>
            </Select>
            <label htmlFor="design-notes">Notes</label>
            <Textarea id="design-notes" />
            <div className="actions">
              <Button type="submit">Preview submission</Button>
              <Button type="reset" variant="secondary">Reset</Button>
              <Button type="button" disabled>Unavailable</Button>
            </div>
          </form>
          <div className="actions">
            <Button type="button" variant="text" onClick={() => setPreview('Text action selected.')}>
              Preview text action
            </Button>
            <Button type="button" variant="quiet" onClick={() => setPreview('Quiet action selected.')}>
              Preview quiet action
            </Button>
          </div>
          <Text role="status">{preview}</Text>
          <Heading as="h3">Input states</Heading>
          <label htmlFor="design-focused">Focused</label>
          <Input id="design-focused" data-focus-preview="" placeholder="Focus ring preview" />
          <label htmlFor="design-error">Error</label>
          <Input id="design-error" aria-invalid="true" aria-describedby="design-error-help" />
          <Text tone="error" id="design-error-help">Enter a runbook name.</Text>
        </Card>
        <Card aria-labelledby="design-type">
          <Heading as="h2" id="design-type">Typography and status</Heading>
          <Heading as="h3">Runbook overview</Heading>
          <Heading as="h4">Review notes</Heading>
          <Text>Use body text for instructions and explanations.</Text>
          <Text tone="muted">Use muted text for supporting details.</Text>
          <div className="design-badges">
            <Badge tone="draft">Draft</Badge>
            <Badge tone="reviewed">Reviewed</Badge>
            <Badge tone="final">Final</Badge>
          </div>
          <Text tone="notice">Draft: advisory only</Text>
        </Card>
      </div>
      <Card aria-labelledby="design-colors">
        <Heading as="h2" id="design-colors">Color tokens</Heading>
        <ul className="design-colors">
          {colors.map(([label, token]) => (
            <li key={token}>
              <span aria-hidden="true" style={{ backgroundColor: `var(${token})` }} />
              <strong>{label}</strong>
              <code>{token}</code>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
