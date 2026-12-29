import test, { before, after } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { existsSync } from 'node:fs'
import { promises as fsp } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { GenesisService } from '../lib/service.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const workspace = path.resolve(here, '..', '..')

const TINY = {
  gvl: '1.0',
  name: 'tiny-test',
  canvas: { width: 96, height: 64, background: '#102030', supersample: 1 },
  seed: 7,
  layers: [
    { type: 'gradient', direction: 'vertical', stops: [[0, '#102030'], [1, '#ff9966']] },
    { type: 'sdf', sdf: 'sd_circle(x, y, 48, 32, 18)', fill: '#ffe08a' },
  ],
  post: [{ type: 'vignette', strength: 0.2 }],
}

let tmpRoot
before(async () => { tmpRoot = await fsp.mkdtemp(path.join(os.tmpdir(), 'dsh-genesis-test-')) })
after(async () => { await fsp.rm(tmpRoot, { recursive: true, force: true }) })

function makeCtx(llm) {
  const registry = new Map()
  if (llm !== undefined) registry.set('llm', llm)
  registry.set('workingDirectory', { defaultDirectory: workspace })
  return { registry, get(name) { return registry.get(name) } }
}

function makeLlm(chunksOrFactory) {
  const calls = []
  return {
    calls,
    stream(options) {
      calls.push(options)
      const chunks = typeof chunksOrFactory === 'function' ? chunksOrFactory(options) : chunksOrFactory
      return (async function* () { for (const chunk of chunks) yield chunk })()
    },
  }
}

function planChunks(text, usage = { inputTokens: 12, outputTokens: 34 }) {
  const cut = Math.floor(text.length / 2)
  return [
    { type: 'text-delta', index: 0, text: text.slice(0, cut) },
    { type: 'text-delta', index: 0, text: text.slice(cut) },
    { type: 'usage', usage },
    { type: 'finish', reason: { kind: 'stop' } },
  ]
}

function configFor(name) {
  return { workspaceDir: workspace, dataDir: path.join(tmpRoot, name) }
}

function hash(buffer) {
  return createHash('sha256').update(buffer).digest('hex')
}

function pngDims(buffer) {
  return { width: buffer.readUInt32BE(16), height: buffer.readUInt32BE(20) }
}

test('bootstrap lists eight presets, assets and defaults; unknown presets are NOT_FOUND', async () => {
  const svc = new GenesisService(makeCtx(), configFor('bootstrap'))
  const boot = await svc.bootstrap()
  assert.equal(boot.presets.length, 8)
  assert.equal(boot.presets[0].id, 'watch')
  assert.ok(boot.presets.every((p) => p.thumbnail && p.labelZh && p.labelEn && p.width > 0))
  assert.equal(boot.starterGvl.gvl, '1.0')
  assert.equal(boot.defaults.seed, 20261221)
  assert.equal(boot.planner.provider, 'deepseek-account')
  assert.equal(boot.planner.model, 'deepseek-flash')
  assert.equal(boot.planner.available, false)
  assert.equal(boot.recovery, null)
  assert.equal(typeof boot.engine.ready, 'boolean')
  assert.equal(boot.limits.maxPromptChars, 4000)

  const preset = await svc.loadPreset('sunset')
  assert.equal(preset.gvl.gvl, '1.0')
  assert.equal(preset.gvl.layers.length, 20)
  const image = await svc.readPresetImage('sunset')
  assert.equal(image.mediaType, 'image/png')
  assert.equal(image.data[0], 0x89)
  await assert.rejects(svc.loadPreset('no-such-preset'), (error) => error.code === 'NOT_FOUND')
  await assert.rejects(svc.readPresetImage('no-such-preset'), (error) => error.code === 'NOT_FOUND')
})

test('render lifecycle: deterministic re-render, edit revision, rollback, rate, favorite, persistence, delete', async (t) => {
  const svc = new GenesisService(makeCtx(), configFor('lifecycle'))
  const boot = await svc.bootstrap()
  if (!boot.engine.ready) { t.skip(`Python engine unavailable: ${boot.engine.probe}`); return }
  const dataDir = boot.engine.dataDir

  const record = await svc.render({ gvl: TINY, prompt: 'unit tiny' })
  assert.match(record.id, /^gen-[a-z0-9]+-[a-f0-9]{6}$/)
  assert.equal(record.status, 'done')
  assert.equal(record.error, null)
  assert.equal(record.prompt, 'unit tiny')
  assert.equal(record.seed, 7)
  assert.equal(record.width, 96)
  assert.equal(record.height, 64)
  assert.equal(record.supersample, 1)
  assert.equal(record.rating, 0)
  assert.equal(record.favorite, false)
  assert.equal(record.planner, null)
  assert.equal(record.imageRev, 1)
  assert.equal(record.versions.length, 1)
  assert.equal(record.versions[0].reason, 'initial')
  assert.equal(typeof record.seconds, 'number')
  assert.ok(record.seconds >= 0)
  assert.equal(record.image, `images/${record.id}.png`)

  const imagePath = path.join(dataDir, record.image)
  const firstBytes = await fsp.readFile(imagePath)
  assert.equal(firstBytes.length, record.imageBytes)
  assert.deepEqual(pngDims(firstBytes), { width: 96, height: 64 })
  const firstHash = hash(firstBytes)
  const state1 = JSON.parse(await fsp.readFile(path.join(dataDir, 'state.json'), 'utf8'))
  assert.equal(state1.records.length, 1)
  assert.equal(state1.records[0].gvl.name, 'tiny-test')

  const again = await svc.retry(record.id)
  assert.equal(again.status, 'done')
  assert.equal(again.imageRev, 2)
  assert.equal(again.versions.length, 1)
  assert.equal(hash(await fsp.readFile(imagePath)), firstHash, 'same spec + seed renders identical bytes')

  const edited = JSON.parse(JSON.stringify(TINY))
  edited.name = 'tiny-edited'
  edited.canvas.width = 128
  const second = await svc.render({ recordId: record.id, gvl: edited, prompt: 'unit edited', seed: 9 })
  assert.equal(second.seed, 9)
  assert.equal(second.width, 128)
  assert.equal(second.prompt, 'unit edited')
  assert.equal(second.versions.length, 2)
  assert.equal(second.versions[1].reason, 'edit')
  assert.deepEqual(pngDims(await fsp.readFile(imagePath)), { width: 128, height: 64 })
  assert.notEqual(hash(await fsp.readFile(imagePath)), firstHash)

  const rolled = await svc.rollback(record.id, 0)
  assert.equal(rolled.versions.length, 3)
  assert.equal(rolled.versions[2].reason, 'rollback')
  assert.equal(rolled.versions[2].rollbackTo, 1)
  assert.deepEqual(rolled.gvl, TINY)
  assert.equal(rolled.seed, 7)
  assert.equal(rolled.width, 96)
  assert.equal(hash(await fsp.readFile(imagePath)), firstHash, 'rollback restores the original GVL and output')

  const rated = await svc.rate(record.id, 87)
  assert.equal(rated.rating, 87)
  await assert.rejects(svc.rate(record.id, 101), (error) => error.code === 'BAD_REQUEST')
  await assert.rejects(svc.rate(record.id, -1), (error) => error.code === 'BAD_REQUEST')
  assert.equal((await svc.favorite(record.id, true)).favorite, true)

  const reopened = new GenesisService(makeCtx(), configFor('lifecycle'))
  const afterRestart = await reopened.bootstrap()
  const stored = afterRestart.records.find((item) => item.id === record.id)
  assert.ok(stored)
  assert.equal(stored.rating, 87)
  assert.equal(stored.favorite, true)
  assert.equal(stored.versions.length, 3)
  assert.equal(stored.gvl.name, 'tiny-test')

  const gvlDownload = await reopened.downloadRecord(record.id, 'gvl')
  assert.equal(JSON.parse(gvlDownload.text).name, 'tiny-test')
  assert.match(gvlDownload.filename, /\.gvl\.json$/)
  const pngDownload = await reopened.downloadRecord(record.id, 'png')
  assert.equal(hash(pngDownload.data), firstHash)

  await reopened.delete(record.id)
  const final = await reopened.bootstrap()
  assert.equal(final.records.length, 0)
  assert.equal(existsSync(imagePath), false)
  await assert.rejects(reopened.rate(record.id, 50), (error) => error.code === 'NOT_FOUND')
})

test('plan streams through ctx.llm.stream, applies UI settings, records usage and survives failed planning', async (t) => {
  const planned = { ...TINY, name: 'llm-tiny', seed: 999, canvas: { ...TINY.canvas, width: 200, height: 150, supersample: 2 } }
  const llm = makeLlm(planChunks('```json\n' + JSON.stringify(planned) + '\n```'))
  const ctx = makeCtx(llm)
  const svc = new GenesisService(ctx, configFor('plan'))
  const boot = await svc.bootstrap()
  if (!boot.engine.ready) { t.skip(`Python engine unavailable: ${boot.engine.probe}`); return }

  const record = await svc.plan({ prompt: 'a sunset', seed: 11, width: 128, height: 96, supersample: 1, forceGeneric: true })
  assert.equal(record.status, 'done')
  assert.equal(record.prompt, 'a sunset')
  assert.equal(record.gvl.name, 'llm-tiny')
  assert.equal(record.gvl.seed, 11, 'UI seed overrides the planned spec')
  assert.equal(record.width, 128)
  assert.equal(record.height, 96)
  assert.equal(record.supersample, 1)
  assert.equal(record.versions.length, 1)
  assert.equal(record.versions[0].reason, 'plan')
  assert.equal(record.planner.provider, 'deepseek-account')
  assert.equal(record.planner.model, 'deepseek-flash')
  assert.deepEqual(record.planner.usage, { inputTokens: 12, outputTokens: 34, totalTokens: 46 })
  assert.equal(typeof record.planner.seconds, 'number')
  assert.deepEqual(pngDims(await fsp.readFile(path.join(boot.engine.dataDir, record.image))), { width: 128, height: 96 })

  assert.equal(llm.calls.length, 1)
  const call = llm.calls[0]
  assert.equal(call.provider, 'deepseek-account')
  assert.equal(call.model, 'deepseek-flash')
  assert.equal(call.maxTokens, 6000)
  assert.match(call.system, /GVL 1\.1/)
  assert.equal(call.messages[0].role, 'user')
  assert.equal(call.messages[0].content[0].type, 'text')
  assert.match(call.messages[0].content[0].text, /a sunset/)
  assert.match(call.messages[0].content[0].text, /128×96/)
  assert.ok(call.signal instanceof AbortSignal)

  const badLlm = makeLlm([{ type: 'text-delta', index: 0, text: 'I cannot draw that.' }, { type: 'finish', reason: { kind: 'stop' } }])
  ctx.registry.set('llm', badLlm)
  let failed
  try {
    await svc.plan({ prompt: 'invalid plan', seed: 3, width: 96, height: 64, supersample: 1 })
    assert.fail('planning should have failed')
  } catch (error) {
    failed = error
  }
  assert.equal(failed.code, 'PLAN_BAD_JSON')
  assert.ok(failed.record)
  assert.equal(failed.record.status, 'error')
  assert.equal(failed.record.errorStage, 'plan')
  assert.equal(failed.record.versions.length, 0)
  assert.equal(failed.record.gvl, null)
  assert.match(failed.record.error, /returned invalid GVL JSON/)
  assert.equal(failed.record.planner.model, 'deepseek-flash')

  const afterFail = await svc.bootstrap()
  assert.ok(afterFail.records.some((item) => item.id === failed.record.id && item.status === 'error'))

  ctx.registry.set('llm', makeLlm(planChunks(JSON.stringify(TINY))))
  const retried = await svc.retry(failed.record.id)
  assert.equal(retried.id, failed.record.id)
  assert.equal(retried.status, 'done')
  assert.equal(retried.prompt, 'invalid plan')
  assert.equal(retried.versions.length, 1)
  assert.equal(retried.versions[0].reason, 'plan')
  assert.deepEqual(pngDims(await fsp.readFile(path.join(boot.engine.dataDir, retried.image))), { width: 96, height: 64 })

  const errorLlm = makeLlm([{ type: 'finish', reason: { kind: 'error', failure: { message: 'boom', code: 'X' } } }])
  ctx.registry.set('llm', errorLlm)
  await assert.rejects(svc.plan({ prompt: 'force error' }), (error) => error.code === 'PLAN_ERROR' && error.record?.status === 'error')
})

test('plan without an LLM service fails cleanly with NO_LLM and creates no record', async () => {
  const svc = new GenesisService(makeCtx(), configFor('no-llm'))
  const before = (await svc.bootstrap()).records.length
  await assert.rejects(svc.plan({ prompt: 'no model' }), (error) => error.code === 'NO_LLM' && /ctx\.llm/.test(error.message))
  const after = await svc.bootstrap()
  assert.equal(after.records.length, before)
})

test('a good planner JSON that the Python engine rejects leaves a retryable error record', async (t) => {
  const broken = { ...TINY, name: 'broken-engine-expr', layers: [{ type: 'field', field: 'no_such_function(x)' }] }
  const svc = new GenesisService(makeCtx(makeLlm(planChunks(JSON.stringify(broken)))), configFor('engine-error'))
  const boot = await svc.bootstrap()
  if (!boot.engine.ready) { t.skip(`Python engine unavailable: ${boot.engine.probe}`); return }

  let failed
  try {
    await svc.plan({ prompt: 'render failure' })
    assert.fail('render should have failed')
  } catch (error) {
    failed = error
  }
  assert.equal(failed.code, 'RENDER_FAILED')
  assert.ok(failed.record)
  assert.equal(failed.record.status, 'error')
  assert.equal(failed.record.errorStage, 'render')
  assert.match(failed.record.error, /render failed/)
  assert.equal(failed.record.versions.length, 1)
  assert.equal(failed.record.gvl.name, 'broken-engine-expr')
  assert.equal(failed.record.image, null)
  assert.equal(failed.record.planner.usage.totalTokens, 46)

  const saved = (await svc.bootstrap()).records.find((item) => item.id === failed.record.id)
  assert.ok(saved)
  assert.equal(saved.status, 'error')

  await assert.rejects(svc.render({ gvl: { gvl: '1.0' } }), (error) => error.code === 'BAD_GVL' && error.record === undefined)
  await assert.rejects(svc.retry('gen-does-not-exist'), (error) => error.code === 'NOT_FOUND')
})

test('history over 300 evicts the oldest eligible records, keeps favourites and failures', async (t) => {
  const dataDir = path.join(tmpRoot, 'trim')
  await fsp.mkdir(dataDir, { recursive: true })
  const base = Date.UTC(2026, 0, 1)
  const records = []
  for (let i = 1; i <= 302; i++) {
    records.push({
      id: `old-${String(i).padStart(4, '0')}`,
      prompt: `old ${i}`, gvl: null, seed: 1, width: 96, height: 64, supersample: 1,
      createdAt: new Date(base + i * 60000).toISOString(),
      updatedAt: new Date(base + i * 60000).toISOString(),
      seconds: 0, rating: 0, favorite: i === 1, status: i === 2 ? 'error' : 'done',
      error: i === 2 ? 'old failure' : null, errorStage: i === 2 ? 'render' : null, errorCode: null,
      source: 'manual', presetId: null, image: null, imageBytes: null, imageRev: 0, planner: null, versions: [],
    })
  }
  records.reverse() // newest first: old-0302 … old-0001
  await fsp.writeFile(path.join(dataDir, 'state.json'), JSON.stringify({ version: 1, records }))
  const svc = new GenesisService(makeCtx(), { workspaceDir: workspace, dataDir })
  const boot = await svc.bootstrap()
  if (!boot.engine.ready) { t.skip(`Python engine unavailable: ${boot.engine.probe}`); return }
  assert.equal(boot.records.length, 302)

  const created = await svc.render({ gvl: TINY, prompt: 'newest after trim' })
  assert.equal(created.status, 'done')
  const after = await svc.bootstrap()
  // The cap counts finished works only: 300 finished + 1 failed record stay.
  assert.equal(after.records.filter((record) => record.status === 'done').length, 300)
  assert.equal(after.records.length, 301)
  const ids = new Set(after.records.map((record) => record.id))
  assert.ok(ids.has(created.id))
  assert.ok(ids.has('old-0001'), 'the oldest favourite survives')
  assert.ok(ids.has('old-0002'), 'the oldest failed record survives')
  assert.equal(ids.has('old-0003'), false, 'oldest eligible record was evicted')
  assert.equal(ids.has('old-0004'), false)
  assert.ok(ids.has('old-0005'), 'only the finished overflow (2) is evicted')
  assert.ok(ids.has('old-0006'), 'newer records are kept')
  assert.ok(ids.has('old-0302'))
  assert.ok(existsSync(path.join(dataDir, 'archive', 'old-0003', 'record.json')), 'evicted record is archived first')
  assert.ok(existsSync(path.join(dataDir, 'archive', 'old-0004', 'record.json')))
})

test('a corrupt state file is quarantined and bootstrap reports a recovery notice', async () => {
  const dataDir = path.join(tmpRoot, 'corrupt')
  await fsp.mkdir(dataDir, { recursive: true })
  await fsp.writeFile(path.join(dataDir, 'state.json'), '{ this is not json')
  const svc = new GenesisService(makeCtx(), { workspaceDir: workspace, dataDir })
  const boot = await svc.bootstrap()
  assert.equal(boot.records.length, 0)
  assert.ok(boot.recovery)
  assert.match(boot.recovery.quarantineFile ?? '', /^state\.corrupt-\d+\.json$/)
  const files = await fsp.readdir(dataDir)
  assert.ok(files.some((name) => /^state\.corrupt-\d+\.json$/.test(name)))
  const quarantined = await fsp.readFile(path.join(dataDir, boot.recovery.quarantineFile), 'utf8')
  assert.equal(quarantined, '{ this is not json')
  assert.equal(existsSync(path.join(dataDir, 'state.json')), false)
})
