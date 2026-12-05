// Microphone capture for voice messages: resamples the device rate to 16 kHz PCM16 mono
// (the format Azure Speech expects) and posts ~100 ms chunks plus an input level.
const TARGET_RATE = 16000;
const CHUNK = 1600;

class RecorderProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / TARGET_RATE;
    this.pending = new Float32Array(0);
    this.pos = 0;
    this.out = new Int16Array(CHUNK);
    this.n = 0;
    this.acc = 0;
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    const merged = new Float32Array(this.pending.length + ch.length);
    merged.set(this.pending);
    merged.set(ch, this.pending.length);
    while (this.pos + 1 < merged.length) {
      const i = Math.floor(this.pos), f = this.pos - i;
      const s = Math.max(-1, Math.min(1, merged[i] * (1 - f) + merged[i + 1] * f));
      this.acc += s * s;
      this.out[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.n === CHUNK) {
        this.port.postMessage({ pcm: this.out.buffer, level: Math.sqrt(this.acc / CHUNK) }, [this.out.buffer]);
        this.out = new Int16Array(CHUNK);
        this.n = 0;
        this.acc = 0;
      }
      this.pos += this.ratio;
    }
    const used = Math.floor(this.pos);
    this.pending = merged.slice(used);
    this.pos -= used;
    return true;
  }
}

registerProcessor("recorder-processor", RecorderProcessor);
