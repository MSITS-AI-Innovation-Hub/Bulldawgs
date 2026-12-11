import { useEffect, useRef, useState } from 'react'
import { startTranscription } from './transcribe'

type DictationSession = { controller: AbortController; stop?: () => void }

export function useVoiceDictation(onTranscript: (text: string) => void) {
  const active = useRef<DictationSession | null>(null)
  const [state, setState] = useState<'idle' | 'preparing' | 'listening' | 'stopping'>('idle')
  const [message, setMessage] = useState('')

  useEffect(() => () => active.current?.controller.abort(), [])

  function cancel() {
    const current = active.current
    active.current = null
    current?.controller.abort()
    setState('idle')
    setMessage('')
  }

  function toggle() {
    if (active.current) {
      if (state === 'preparing') cancel()
      if (state === 'listening') active.current?.stop?.()
      return
    }
    const current: DictationSession = { controller: new AbortController() }
    active.current = current
    setState('preparing')
    setMessage('Connecting to Amazon Transcribe…')

    function update(nextState: typeof state, nextMessage: string) {
      if (active.current !== current) return
      if (nextState === 'idle') active.current = null
      setState(nextState)
      setMessage(nextMessage)
    }

    const session = startTranscription(current.controller.signal, {
      listening: () => update('listening', 'Listening…'),
      finishing: () => update('stopping', 'Finishing dictation…'),
      failed: (reason) => update('idle', reason),
      complete: (text) => {
        if (active.current !== current) return
        if (text) onTranscript(text)
        update('idle', text ? 'Dictation added. Review your question before sending.' : 'No speech was detected.')
      },
    })
    current.stop = session.stop
  }

  return { state, message, toggle, cancel }
}
