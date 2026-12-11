import { crc32 } from 'node:zlib'
import { afterEach, expect, it, vi } from 'vitest'
import { startTranscription } from './transcribe'
import { audioEvent, transcriptEvents } from './transcribe-events'

vi.mock('./auth', () => ({
  demoMode: false,
  auth: { token: async () => 'test-access-token' },
}))

const url = 'wss://transcribestreaming.us-east-1.amazonaws.com:8443/stream-transcription-websocket'

function transcriptFrame(id: string, start: number, text: string, partial = false) {
  const headers = Buffer.concat([
    [':message-type', 'event'],
    [':event-type', 'TranscriptEvent'],
    [':content-type', 'application/json'],
  ].map(([name, value]) => Buffer.concat([
    Buffer.from([name.length]), Buffer.from(name), Buffer.from([7, 0, value.length]), Buffer.from(value),
  ])))
  const payload = Buffer.from(JSON.stringify({ Transcript: { Results: [
    { ResultId: id, StartTime: start, IsPartial: partial, Alternatives: [{ Transcript: text }] },
  ] } }))
  const frame = new Uint8Array(16 + headers.length + payload.length)
  const view = new DataView(frame.buffer)
  view.setUint32(0, frame.length)
  view.setUint32(4, headers.length)
  view.setUint32(8, crc32(frame.subarray(0, 8)))
  frame.set(headers, 12)
  frame.set(payload, 12 + headers.length)
  view.setUint32(frame.length - 4, crc32(frame.subarray(0, -4)))
  return frame
}

afterEach(() => vi.unstubAllGlobals())

it('encodes the audio message and validates checksums on transcript frames', () => {
  const pcm = new Uint8Array([1, 2, 3, 4])
  const frame = audioEvent(pcm)
  const view = new DataView(frame.buffer)
  expect(view.getUint32(0)).toBe(frame.length)
  expect(view.getUint32(8)).toBe(crc32(frame.subarray(0, 8)))
  expect(view.getUint32(frame.length - 4)).toBe(crc32(frame.subarray(0, -4)))
  expect(frame.subarray(12 + view.getUint32(4), -4)).toEqual(pcm)
  expect(new TextDecoder().decode(frame)).toContain('AudioEvent')
  const response = transcriptFrame('first', 0, 'Hello')
  expect(transcriptEvents(response.buffer)[0].Alternatives?.[0].Transcript).toBe('Hello')
  response[response.length - 1] ^= 1
  expect(() => transcriptEvents(response.buffer)).toThrow('Invalid transcription response')
})

it('streams audio, drains final transcripts on Stop, and closes microphone tracks', async () => {
  const microphoneStop = vi.fn()
  const ctx = {
    resume: vi.fn().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
    audioWorklet: { addModule: vi.fn().mockResolvedValue(undefined) },
    createMediaStreamSource: () => ({ connect: (processor: unknown) => processor }),
  }
  const processor = {
    connect: vi.fn(),
    disconnect: vi.fn(),
    port: {
      close: vi.fn(),
      postMessage: vi.fn(),
      onmessage: vi.fn<(event: { data: Uint8Array | null }) => void>(),
    },
  }
  const socket = {
    readyState: 1,
    bufferedAmount: 0,
    send: vi.fn(),
    close: vi.fn(),
    onopen: vi.fn(),
    onmessage: vi.fn<(event: { data: ArrayBuffer }) => void>(),
    onclose: vi.fn<(event: { wasClean: boolean }) => void>(),
  }
  const connection = vi.fn(function () { return socket })
  vi.stubGlobal('WebSocket', Object.assign(connection, { OPEN: 1 }))
  vi.stubGlobal('AudioContext', function () { return ctx })
  vi.stubGlobal('AudioWorkletNode', function () { return processor })
  vi.stubGlobal('navigator', {
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop: microphoneStop }] }) },
  })
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ url, sampleRate: 16000 })))
  vi.stubGlobal('fetch', fetch)
  const events = { listening: vi.fn(), finishing: vi.fn(), complete: vi.fn(), failed: vi.fn() }
  const session = startTranscription(new AbortController().signal, events)
  await vi.waitFor(() => expect(connection).toHaveBeenCalledWith(url))
  expect(fetch).toHaveBeenCalledWith(
    expect.stringMatching(/\/chat\/dictation\/session$/),
    expect.objectContaining({ headers: expect.objectContaining({ Authorization: 'Bearer test-access-token' }) }),
  )
  socket.onopen()
  expect(events.listening).toHaveBeenCalledOnce()
  processor.port.onmessage({ data: new Uint8Array([1, 2]) })
  expect(socket.send).toHaveBeenCalledWith(audioEvent(new Uint8Array([1, 2])))
  session.stop()
  expect(events.finishing).toHaveBeenCalledOnce()
  expect(microphoneStop).toHaveBeenCalledOnce()
  processor.port.onmessage({ data: null })
  expect(socket.send).toHaveBeenLastCalledWith(audioEvent(new Uint8Array()))
  socket.onmessage({ data: transcriptFrame('later', 2, 'world').buffer })
  socket.onmessage({ data: transcriptFrame('first', 0, 'draft', true).buffer })
  socket.onmessage({ data: transcriptFrame('first', 0, 'Hello').buffer })
  socket.onclose({ wasClean: true })
  expect(events.complete).toHaveBeenCalledWith('Hello world')
  expect(events.failed).not.toHaveBeenCalled()
  expect(ctx.close).toHaveBeenCalledOnce()
})
