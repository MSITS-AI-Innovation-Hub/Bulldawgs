import config from './config'
import { authenticatedChatPost, SessionExpired } from './api'
import { demoMode } from './auth'
import processorUrl from './dictation-processor.js?url&no-inline'
import { audioEvent, transcriptEvents } from './transcribe-events'

const sampleRate = 16000
const microphoneMessage = 'Microphone access is unavailable. Check your permissions or type your question.'

export function requestDictationSession(signal: AbortSignal) {
  return authenticatedChatPost(`${config.endpoint}/dictation/session`, {}, signal, (status, body) => {
    if (status === 429) throw new Error('Dictation is busy. Try again in a moment.')
    const session = body as { url?: unknown; sampleRate?: number } | null
    if (status !== 200 || typeof session?.url !== 'string' || session.sampleRate !== sampleRate)
      throw new Error('AWS dictation is unavailable. Try again or type your question.')
    const url = new URL(session.url)
    if (url.protocol !== 'wss:' || url.port !== '8443' || url.username || url.password || url.hash ||
      !/^transcribestreaming\.[a-z0-9-]+\.amazonaws\.com$/.test(url.hostname) ||
      url.pathname !== '/stream-transcription-websocket')
      throw new Error('The dictation connection was invalid.')
    return session.url
  })
}

type Events = {
  listening: () => void
  finishing: () => void
  complete: (text: string) => void
  failed: (message: string) => void
}

export function startTranscription(signal: AbortSignal, events: Events) {
  let context: AudioContext | undefined
  let stream: MediaStream | undefined
  let worklet: AudioWorkletNode | undefined
  let socket: WebSocket | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  let finished = false
  let stopping = false
  const finalResults = new Map<string, { start: number; text: string }>()

  function releaseMicrophone() {
    stream?.getTracks().forEach((track) => track.stop())
    stream = undefined
  }

  function dispose() {
    if (finished) return
    finished = true
    clearTimeout(timer)
    signal.removeEventListener('abort', dispose)
    releaseMicrophone()
    worklet?.port.close()
    worklet?.disconnect()
    if (context && context.state !== 'closed') void context.close().catch(() => {})
    socket?.close()
  }

  function fail(message: string) {
    if (finished) return
    dispose()
    events.failed(message)
  }

  function stop() {
    if (finished || stopping || !worklet) return
    stopping = true
    events.finishing()
    releaseMicrophone()
    worklet.port.postMessage('flush')
    clearTimeout(timer)
    timer = setTimeout(() => fail('Dictation did not finish. Try again or type your question.'), 8000)
  }

  async function connect() {
    if (demoMode) {
      fail('Sign in to the live app to use AWS dictation.')
      return
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext || !window.AudioWorkletNode) {
      fail(microphoneMessage)
      return
    }
    try {
      context = new AudioContext({ sampleRate })
      // Resume within the click so the user gesture applies.
      const resumed = context.resume()
      void resumed.catch(() => {})
      const microphone = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } })
      if (finished) {
        microphone.getTracks().forEach((track) => track.stop())
        return
      }
      stream = microphone
      await resumed
      if (finished) return
      await context.audioWorklet.addModule(processorUrl)
      if (finished) return
      const url = await requestDictationSession(signal)
      if (finished) return
      const connection = new WebSocket(url)
      socket = connection
      connection.binaryType = 'arraybuffer'
      connection.onopen = () => {
        if (finished || !context || !stream) return
        try {
          const source = context.createMediaStreamSource(stream)
          const processor = new AudioWorkletNode(context, 'pi-dictation', { channelCount: 1, channelCountMode: 'explicit' })
          worklet = processor
          processor.onprocessorerror = () => fail('Microphone audio could not be processed.')
          processor.port.onmessage = ({ data }: MessageEvent<Uint8Array | null>) => {
            if (finished) return
            if (connection.readyState !== WebSocket.OPEN || connection.bufferedAmount > 256_000) {
              fail('The dictation connection could not keep up. Try again or type your question.')
              return
            }
            connection.send(audioEvent(data ?? new Uint8Array()))
          }
          // Silent output keeps the worklet running.
          source.connect(processor).connect(context.destination)
          clearTimeout(timer)
          timer = setTimeout(stop, 60_000)
          events.listening()
        } catch {
          fail('Microphone audio could not be processed.')
        }
      }
      connection.onmessage = ({ data }: MessageEvent<ArrayBuffer>) => {
        if (finished) return
        try {
          for (const result of transcriptEvents(data)) {
            const text = result.Alternatives?.[0]?.Transcript?.trim()
            if (!result.IsPartial && text)
              finalResults.set(result.ResultId, { start: result.StartTime, text })
          }
        } catch {
          fail('Amazon Transcribe could not complete dictation. Try again or type your question.')
        }
      }
      connection.onerror = () => fail('Could not connect to Amazon Transcribe. Try again or type your question.')
      connection.onclose = ({ wasClean }) => {
        if (finished) return
        if (!stopping || !wasClean) {
          fail('The dictation connection ended early. Try again or type your question.')
          return
        }
        const transcript = [...finalResults.values()].sort((a, b) => a.start - b.start).map((result) => result.text).join(' ')
        dispose()
        events.complete(transcript)
      }
    } catch (error) {
      if (error instanceof SessionExpired) fail(error.message)
      else if (error instanceof DOMException && ['NotAllowedError', 'NotFoundError', 'NotReadableError'].includes(error.name))
        fail(microphoneMessage)
      else fail(error instanceof Error ? error.message : 'Could not start dictation.')
    }
  }

  if (!signal.aborted) {
    signal.addEventListener('abort', dispose, { once: true })
    timer = setTimeout(() => fail('Dictation could not start in time. Try again or type your question.'), 30_000)
    void connect()
  }
  return { stop }
}
