// Runs in a dedicated audio-rendering thread (AudioWorkletGlobalScope).
// Accumulates 10 ms of audio using the browser's actual AudioContext clock.

const FRAME_MS = 10;
const CHUNK_SIZE = Math.max(1, Math.round(sampleRate * FRAME_MS / 1000));

class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buf = new Float32Array(CHUNK_SIZE);
    this._offset = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;

    for (let i = 0; i < channel.length; i++) {
      this._buf[this._offset++] = channel[i];

      if (this._offset === CHUNK_SIZE) {
        // Transfer the filled buffer to the main thread (zero-copy).
        this.port.postMessage({ samples: this._buf.buffer }, [this._buf.buffer]);
        this._buf = new Float32Array(CHUNK_SIZE);
        this._offset = 0;
      }
    }

    return true;
  }
}

registerProcessor('pcm-processor', PCMProcessor);
