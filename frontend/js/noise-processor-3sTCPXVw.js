// Lightweight, continuous noise reduction after the browser's audio processing.
// The soft gate never closes completely, preserving quiet consonants.
class AdaptiveNoiseProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.previousInput = 0
    this.previousOutput = 0
    this.noise = 0.002
    this.gain = 1
    this.energy = 0.000004
    this.highpass = Math.exp(-2 * Math.PI * 75 / sampleRate)
    this.smoothing = Math.exp(-1 / (sampleRate * 0.025))
  }

  process(inputs, outputs) {
    const channels = inputs[0]
    const output = outputs[0]?.[0]
    if (!output) return true
    if (!channels?.length) { output.fill(0); return true }
    for (let i = 0; i < output.length; i++) {
      let input = 0
      for (const channel of channels) input += channel[i] || 0
      input /= channels.length
      const filtered = this.highpass * (this.previousOutput + input - this.previousInput)
      this.previousInput = input
      this.previousOutput = filtered
      this.energy = this.smoothing * this.energy + (1 - this.smoothing) * filtered * filtered
      const rms = Math.sqrt(Math.max(0, this.energy))
      // Slowly track low-energy background sound without learning speech peaks.
      if (rms < this.noise * 1.6) {
        this.noise = Math.max(0.0004, Math.min(0.015, this.noise * 0.99995 + rms * 0.00005))
      }
      const ratio = rms / Math.max(this.noise, 0.0004)
      const target = Math.max(0.45, Math.min(1, (ratio - 0.7) / 2))
      const speed = target > this.gain ? 0.012 : 0.0015
      this.gain += (target - this.gain) * speed
      output[i] = Math.max(-1, Math.min(1, filtered * this.gain))
    }
    return true
  }
}

registerProcessor('adaptive-noise-processor', AdaptiveNoiseProcessor)
