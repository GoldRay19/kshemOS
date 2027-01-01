import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
const inline = read('./audioStreamingService.js').match(/const workletCode = `([\s\S]*?)`;/)[1];

function capture(source, sampleRate, samples, blockSize) {
  const chunks = [];
  let processor;
  runInNewContext(source, {
    sampleRate,
    AudioWorkletProcessor: class {
      port = { postMessage: ({ buffer }) => chunks.push(new Int16Array(buffer)) };
    },
    registerProcessor(name, Processor) {
      processor = new Processor();
    },
  });
  for (let i = 0; i < samples.length; i += blockSize) {
    processor.process([[samples.subarray(i, i + blockSize)]]);
  }
  return chunks;
}

for (const [name, source] of [
  ['inline', inline],
  ['fallback', read('../public/audioWorkletProcessor.js')],
  ['source', read('./audioWorkletProcessor.js')],
]) {
  for (const rate of [44100, 48000]) {
    test(`${name} produces identical 16 kHz PCM across render blocks at ${rate} Hz`, () => {
      const input = Float32Array.from({ length: rate * 0.3 }, (_, i) => (i % 17 - 8) / 8);
      const blocks = capture(source, rate, input, 128);
      assert.deepEqual(blocks.map((chunk) => chunk.length), [2400, 2400]);
      assert.deepEqual(blocks, capture(source, rate, input, input.length));
    });
  }
}
