// A local, single-model TinyASR session worker. One line in, one line out.
// Assets are supplied by the caller. No network access or npm dependencies.
'use strict';
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { gunzipSync } = require('node:zlib');

const [dir, file, language] = process.argv.slice(2);
const read = name => readFileSync(join(dir, name));
const wasm = new WebAssembly.Module(read('tinyasr.wasm'));
const x = new WebAssembly.Instance(wasm, { env: { now: () => performance.now() / 1000 } }).exports;
const err = x.tinyasr_alloc(512);
const decode = new TextDecoder();
function cString(p) {
  const bytes = new Uint8Array(x.memory.buffer, p);
  return decode.decode(bytes.subarray(0, bytes.indexOf(0)));
}
function checked(handle) {
  if (!handle) throw new Error(cString(err) || 'TinyASR initialization failed');
  return handle;
}
function using(bytes, fn) {
  const n = bytes.byteLength;
  const p = x.tinyasr_alloc(n);
  try {
    new Uint8Array(x.memory.buffer, p, n).set(bytes);
    return fn(p, n);
  } finally {
    x.tinyasr_dealloc(p, n);
  }
}
const asset = (name, fn) => using(gunzipSync(read(name + '.gz'), { maxOutputLength: 128 << 20 }), fn);
const model = asset(file, (m, n) =>
  asset('silero_vad.onnx', (v, k) => checked(x.tinyasr_load(m, n, v, k, err, 512)))
);
asset('tinypar.tpar', (p, n) => checked(x.tinyasr_set_para(model, p, n, err, 512)));
let session = 0;
function processLine(line) {
  if (line === 'start') {
    if (session) throw new Error('Unfinished TinyASR stream');
    session = using(Buffer.from(language + '\0'), p =>
      checked(x.tinyasr_session_new(model, p, 0, 16, 0, err, 512))
    );
    return '[]';
  }
  if (!session) throw new Error('Missing TinyASR session');
  if (line === 'finish') {
    const ptr = x.tinyasr_session_finish(session);
    const out = ptr ? cString(ptr) : '[]';
    x.tinyasr_session_free(session);
    session = 0;
    return out;
  }
  const pcm = Buffer.from(line, 'base64');
  const samples = new Float32Array(pcm.length / 2);
  for (let i = 0; i < samples.length; i++) samples[i] = pcm.readInt16LE(i * 2) / 32768;
  return using(new Uint8Array(samples.buffer), p => {
    const ptr = x.tinyasr_session_push(session, p, samples.length);
    return ptr ? cString(ptr) : '[]';
  });
}
const input = createInterface({ input: process.stdin, terminal: false });
input.on('line', line => console.log(processLine(line)));
input.on('close', () => {
  if (session) x.tinyasr_session_free(session);
  x.tinyasr_free(model);
  x.tinyasr_dealloc(err, 512);
});
console.log('ready');
