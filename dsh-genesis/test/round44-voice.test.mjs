import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import vm from 'node:vm'

async function loadPlugin() {
  const source = await readFile(new URL('../client.js', import.meta.url), 'utf8')
  let loaded
  const context = {
    window: { __ModuleLoader__: { load(definition) { loaded = definition } } },
    console, setTimeout, clearTimeout, setInterval, clearInterval, Intl, AbortController,
  }
  vm.runInNewContext(source, context, { filename: 'client.js' })
  const fakeReact = { createElement() {}, useEffect() {}, useMemo() {}, useRef() {}, useState() {} }
  const plugin = loaded.factory((name) => { if (name === 'react') return fakeReact; throw new Error('unexpected ' + name) })
  return { plugin, source }
}

const CATALOG = {
  maxAudioBytes: 100000,
  maxDurationSeconds: 1,
  selection: { mode: 'auto', providerId: 'cloud-other', language: 'auto' },
  providers: [{ id: 'sensevoice-local', location: 'host-local', languages: ['zh'], preparation: { phase: 'ready' } }],
}
const WAV = null // created through the module's encoder in tests

function fakeSpeech(reply = { text: 'hello' }) {
  const calls = []; let lastRequest
  return { calls, catalog: async () => { calls.push('catalog'); return { ok: true, value: CATALOG } },
    transcribe: async (request, signal) => { calls.push('transcribe'); lastRequest = request; return { ok: true, value: reply } }, get lastRequest() { return lastRequest } }
}
function fakeCapture(calls, stop) {
  return { start: async () => { calls.push('capture-start') }, stop: async () => { calls.push('capture-stop'); return stop() }, abort: () => { calls.push('capture-abort') } }
}
function deferred() { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b }); return { promise, resolve, reject } }

test('Round44 voice helper: exact local zh provider only, insert preserves original, canonical 16k mono PCM16 WAV', async () => {
  const { plugin } = await loadPlugin(); const v = plugin.__test.voice
  assert.equal(v.pickLocalVoiceProvider(CATALOG).ok, true)
  assert.equal(v.pickLocalVoiceProvider({ ...CATALOG, providers: [{ ...CATALOG.providers[0], location: 'cloud' }] }).error, 'not-local')
  assert.equal(v.pickLocalVoiceProvider({ ...CATALOG, providers: [{ ...CATALOG.providers[0], id: 'other' }] }).error, 'no-provider')
  assert.equal(v.pickLocalVoiceProvider({ ...CATALOG, providers: [{ ...CATALOG.providers[0], languages: ['en'] }] }).error, 'no-zh')
  assert.equal(v.pickLocalVoiceProvider({ ...CATALOG, providers: [{ ...CATALOG.providers[0], preparation: { phase: 'unprepared' } }] }).error, 'not-ready')
  let r = v.insertTranscript('ABCD', 2, 4, 'XY', 100); assert.equal(r.ok, true); assert.equal(r.value, 'ABXY')
  r = v.insertTranscript('ABCD', 2, 2, 'XY', 100); assert.equal(r.value, 'ABXYCD'); assert.equal(r.caret, 4)
  r = v.insertTranscript('12345', 1, 1, 'abcdef', 8); assert.equal(r.ok, false); assert.equal(r.reason, 'too-long')
  const bytes = v.encodeWav16k(new Float32Array([0, 0.5, -0.5])); const dv = new DataView(bytes.buffer)
  assert.equal(new TextDecoder().decode(bytes.subarray(0, 4)), 'RIFF'); assert.equal(new TextDecoder().decode(bytes.subarray(8, 12)), 'WAVE')
  assert.equal(dv.getUint32(24, true), 16000); assert.equal(dv.getUint16(22, true), 1); assert.equal(dv.getUint16(34, true), 16)
  assert.equal(bytes.byteLength, 44 + 6)
})

test('Round44 voice flow: explicit local, normal preview→insert only, concurrent start refused, request is PCM16 WAV', async () => {
  const { plugin, source } = await loadPlugin(); const v = plugin.__test.voice
  const states = []; const calls = []; const speech = fakeSpeech(); const bytes = v.encodeWav16k(new Float32Array([0.1, -0.2]))
  const c = v.createVoiceController({ getSpeech: () => speech, onState: (s) => states.push(s), createCapture: () => fakeCapture(calls, () => bytes) })
  assert.equal(await c.start('normal'), true); assert.equal(c.getState().phase, 'recording')
  assert.equal(await c.start('advanced'), false); assert.equal(speech.calls.filter(x => x === 'catalog').length, 1)
  assert.equal(await c.stop(), true); assert.equal(c.getState().phase, 'preview'); assert.equal(c.getState().transcript, 'hello')
  assert.deepEqual(speech.calls, ['catalog', 'transcribe'])
  assert.equal(speech.lastRequest.providerId, 'sensevoice-local'); assert.equal(speech.lastRequest.language, 'zh')
  assert.equal(typeof speech.lastRequest.audioBase64, 'string'); assert.ok(speech.lastRequest.audioBase64.length > 0)
  assert.match(source, /renderVoiceControls\('normal'\)/); assert.match(source, /renderVoiceControls\('advanced'\)/)
  const ins = v.insertTranscript('AB', 1, 1, c.getState().transcript, 100)
  assert.equal(ins.ok, true); assert.equal(ins.value, 'AhelloB')
  assert.equal(speech.calls.length, 2)
  c.complete('inserted', String(ins.added)); assert.equal(c.getState().phase, 'idle'); assert.equal(c.getState().code, 'inserted')
  const handler = source.slice(source.indexOf('function insertVoiceTranscript'), source.indexOf('function renderVoiceControls'))
  assert.doesNotMatch(handler, /callHost|onPlan|onRender|setRecords/)
  c.dispose()
})

test('Round44 voice flow: provider errors, permission denial, failed transcription and busy input stay safe', async () => {
  const { plugin } = await loadPlugin(); const v = plugin.__test.voice
  let states = []; let calls = []
  let c = v.createVoiceController({ getSpeech: () => ({ catalog: async () => { throw Object.assign(new Error('failed to fetch'), { code: 'gateway/peer-disposed' }) }, transcribe: async () => null }), onState: s => states.push(s), createCapture: () => fakeCapture(calls, () => new Uint8Array(1)) })
  assert.equal(await c.start('normal'), false); assert.equal(c.getState().phase, 'error'); assert.equal(c.getState().code, 'disconnected'); assert.deepEqual(calls, [])
  states = []; let grabber = { catalog: async () => ({ ok: true, value: { ...CATALOG, providers: [{ ...CATALOG.providers[0], preparation: { phase: 'unprepared' } }] } }), transcribe: async () => null }
  c = v.createVoiceController({ getSpeech: () => grabber, onState: s => states.push(s), createCapture: () => fakeCapture(calls, () => new Uint8Array(1)) })
  assert.equal(await c.start('normal'), false); assert.equal(c.getState().code, 'not-ready'); assert.deepEqual(calls, [])
  c = v.createVoiceController({ getSpeech: () => fakeSpeech(), createCapture: () => ({ start: async () => { throw Object.assign(new Error('denied'), { name: 'NotAllowedError' }) }, stop: async () => new Uint8Array(1), abort() {} }), onState: () => {}, now: () => 0 })
  assert.equal(await c.start('normal'), false); assert.equal(c.getState().code, 'permission')
  c = v.createVoiceController({ getSpeech: () => ({ catalog: async () => ({ ok: true, value: CATALOG }), transcribe: async () => ({ ok: false, error: { code: 'speech/transcription-failed', message: 'fail' } }) }), createCapture: () => fakeCapture([], () => new Uint8Array(1)), onState: () => {}, now: () => 0 })
  await c.start('normal'); assert.equal(await c.stop(), false); assert.equal(c.getState().phase, 'error')
})

test('Round44 voice flow: cancel during recording and late stop/transcribe results never reach preview or insertion', async () => {
  const { plugin } = await loadPlugin(); const v = plugin.__test.voice
  const states = []; const calls = []; const speech = fakeSpeech(); const gate = deferred(); const bytes = v.encodeWav16k(new Float32Array([0.1, -0.2]))
  const c = v.createVoiceController({ getSpeech: () => speech, onState: s => states.push(s), createCapture: () => fakeCapture(calls, () => gate.promise) })
  assert.equal(await c.start('normal'), true)
  const stopping = c.stop()
  assert.equal(c.getState().phase, 'transcribing')
  c.cancel('cancelled'); assert.equal(c.getState().phase, 'idle'); assert.equal(c.getState().code, 'cancelled'); assert.equal(c.getState().transcript, '')
  gate.resolve(bytes); await stopping
  assert.equal(c.getState().phase, 'idle'); assert.equal(c.getState().transcript, ''); assert.equal(speech.calls.includes('transcribe'), false)
  assert.ok(calls.includes('capture-abort'))
  c.dispose()
})
