class DictationProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.pcm = new Uint8Array(3200)
    this.used = 0
    this.port.onmessage = () => {
      this.stopped = true
      this.flush()
      this.port.postMessage(null)
    }
  }

  flush() {
    if (!this.used) return
    const chunk = this.pcm.slice(0, this.used)
    this.port.postMessage(chunk, [chunk.buffer])
    this.used = 0
  }

  process(inputs) {
    if (this.stopped) return false
    const samples = inputs[0]?.[0]
    if (!samples) return true
    const view = new DataView(this.pcm.buffer)
    for (const sample of samples) {
      const value = Math.min(1, Math.max(-1, sample))
      view.setInt16(this.used, value * (value < 0 ? 32768 : 32767), true)
      this.used += 2
      if (this.used === this.pcm.length) this.flush()
    }
    return true
  }
}

registerProcessor('pi-dictation', DictationProcessor)
