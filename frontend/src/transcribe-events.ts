const encoder = new TextEncoder()
const decoder = new TextDecoder()

function crc32(bytes: Uint8Array) {
  let crc = 0xffffffff
  for (const byte of bytes) {
    crc ^= byte
    for (let bit = 0; bit < 8; bit++)
      crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0)
  }
  return (crc ^ 0xffffffff) >>> 0
}

const audioHeaders = [
  [':content-type', 'application/octet-stream'],
  [':event-type', 'AudioEvent'],
  [':message-type', 'event'],
].flatMap(([name, value]) => [
  name.length, ...encoder.encode(name), 7, 0, value.length, ...encoder.encode(value),
])

export function audioEvent(pcm: Uint8Array) {
  const message = new Uint8Array(16 + audioHeaders.length + pcm.length)
  const view = new DataView(message.buffer)
  view.setUint32(0, message.length)
  view.setUint32(4, audioHeaders.length)
  view.setUint32(8, crc32(message.subarray(0, 8)))
  message.set(audioHeaders, 12)
  message.set(pcm, 12 + audioHeaders.length)
  view.setUint32(message.length - 4, crc32(message.subarray(0, message.length - 4)))
  return message
}

type TranscriptResult = {
  ResultId: string
  IsPartial: boolean
  StartTime: number
  Alternatives?: { Transcript?: string }[]
}

export function transcriptEvents(data: ArrayBuffer): TranscriptResult[] {
  const results: TranscriptResult[] = []
  const bytes = new Uint8Array(data)
  for (let offset = 0; offset < bytes.length;) {
    const view = new DataView(data, offset)
    const size = view.getUint32(0)
    const headerEnd = 12 + view.getUint32(4)
    if (size < headerEnd + 4 || size > view.byteLength ||
      view.getUint32(8) !== crc32(bytes.subarray(offset, offset + 8)) ||
      view.getUint32(size - 4) !== crc32(bytes.subarray(offset, offset + size - 4)))
      throw new Error('Invalid transcription response.')

    const headers: Record<string, string> = {}
    for (let position = 12; position < headerEnd;) {
      const nameLength = view.getUint8(position++)
      const name = decoder.decode(bytes.subarray(offset + position, offset + position + nameLength))
      position += nameLength
      if (view.getUint8(position++) !== 7) throw new Error('Invalid transcription response.')
      const length = view.getUint16(position)
      position += 2
      if (position + length > headerEnd) throw new Error('Invalid transcription response.')
      headers[name] = decoder.decode(bytes.subarray(offset + position, offset + position + length))
      position += length
    }
    if (headers[':message-type'] !== 'event')
      throw new Error('Amazon Transcribe could not complete dictation. Try again or type your question.')
    if (headers[':event-type'] === 'TranscriptEvent') {
      const body = JSON.parse(decoder.decode(bytes.subarray(offset + headerEnd, offset + size - 4)))
      results.push(...(body.Transcript.Results as TranscriptResult[]))
    }
    offset += size
  }
  return results
}
