import test, { before, after } from 'node:test'
import assert from 'node:assert/strict'
import { promises as fsp } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createGenesisRouteHandler } from '../index.js'
import { GenesisService } from '../lib/service.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const workspace = path.resolve(here, '..', '..')
const ROUTE = 'http://localhost/api/genesis'

const TINY = {
  gvl: '1.0',
  name: 'route-tiny',
  canvas: { width: 96, height: 64, background: '#102030', supersample: 1 },
  seed: 5,
  layers: [
    { type: 'gradient', direction: 'vertical', stops: [[0, '#102030'], [1, '#ff9966']] },
    { type: 'sdf', sdf: 'sd_circle(x, y, 48, 32, 18)', fill: '#ffe08a' },
  ],
}

let tmpRoot
let handler

before(async () => {
  tmpRoot = await fsp.mkdtemp(path.join(os.tmpdir(), 'dsh-genesis-route-'))
  const ctx = {
    get(name) {
      if (name === 'workingDirectory') return { defaultDirectory: workspace }
      return undefined
    },
  }
  const service = new GenesisService(ctx, { workspaceDir: workspace, dataDir: path.join(tmpRoot, 'data') })
  handler = createGenesisRouteHandler(service)
})
after(async () => { await fsp.rm(tmpRoot, { recursive: true, force: true }) })

async function post(payload) {
  const body = typeof payload === 'string' ? payload : JSON.stringify(payload)
  const response = await handler(new Request(ROUTE, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body,
  }))
  return { response, body: await response.json() }
}

test('POST bootstrap returns the documented envelope; bad requests come back as ok:false', async () => {
  const boot = await post({ action: 'bootstrap' })
  assert.equal(boot.response.status, 200)
  assert.equal(boot.body.ok, true)
  assert.equal(boot.body.value.presets.length, 8)
  assert.equal(boot.body.value.engine.workspace, workspace)
  assert.equal(boot.body.value.planner.provider, 'deepseek-account')

  const unknown = await post({ action: 'nope' })
  assert.equal(unknown.response.status, 200)
  assert.equal(unknown.body.ok, false)
  assert.equal(unknown.body.error.code, 'BAD_ACTION')

  const broken = await post('{not json')
  assert.equal(broken.body.ok, false)
  assert.equal(broken.body.error.code, 'BAD_REQUEST')

  const arrayBody = await post([])
  assert.equal(arrayBody.body.ok, false)
  assert.equal(arrayBody.body.error.code, 'BAD_REQUEST')
})

test('rendering through the route serves images and downloads', async (t) => {
  const boot = await post({ action: 'bootstrap' })
  if (!boot.body.value.engine.ready) { t.skip('Python engine unavailable'); return }

  const rendered = await post({ action: 'render', gvl: TINY, prompt: 'route tiny' })
  assert.equal(rendered.body.ok, true)
  const record = rendered.body.value.record
  assert.equal(record.status, 'done')

  const image = await handler(new Request(`${ROUTE}?asset=image&id=${record.id}&v=${record.imageRev}`))
  assert.equal(image.status, 200)
  assert.equal(image.headers.get('content-type'), 'image/png')
  const bytes = Buffer.from(await image.arrayBuffer())
  assert.equal(bytes[0], 0x89)
  assert.equal(bytes.readUInt32BE(16), 96)

  const downloadPng = await handler(new Request(`${ROUTE}?download=png&id=${record.id}`))
  assert.equal(downloadPng.status, 200)
  assert.match(downloadPng.headers.get('content-disposition') ?? '', /attachment; filename="genesis-.*\.png"/)
  assert.deepEqual(Buffer.from(await downloadPng.arrayBuffer()), bytes)

  const downloadGvl = await handler(new Request(`${ROUTE}?download=gvl&id=${record.id}`))
  assert.equal(downloadGvl.status, 200)
  assert.match(downloadGvl.headers.get('content-disposition') ?? '', /\.gvl\.json"/)
  const gvl = JSON.parse(await downloadGvl.text())
  assert.equal(gvl.name, 'route-tiny')

  const presetThumb = await handler(new Request(`${ROUTE}?asset=preset&id=watch`))
  assert.equal(presetThumb.status, 200)
  assert.equal(presetThumb.headers.get('content-type'), 'image/png')

  const missing = await handler(new Request(`${ROUTE}?asset=image&id=gen-missing-000000`))
  assert.equal(missing.status, 404)
  assert.equal((await missing.json()).ok, false)

  const wrongMethod = await handler(new Request(ROUTE, { method: 'DELETE' }))
  assert.equal(wrongMethod.status, 405)
})

test('failed renders still return the failure record alongside the error', async (t) => {
  const boot = await post({ action: 'bootstrap' })
  if (!boot.body.value.engine.ready) { t.skip('Python engine unavailable'); return }
  const broken = { ...TINY, layers: [{ type: 'field', field: 'no_such_function(x)' }] }
  const result = await post({ action: 'render', gvl: broken, prompt: 'broken' })
  assert.equal(result.body.ok, false)
  assert.ok(result.body.record)
  assert.equal(result.body.record.status, 'error')
  assert.equal(result.body.record.errorStage, 'render')
  assert.equal(result.body.error.code, 'RENDER_FAILED')
})

test('local language route serves only the five bundled catalogs', async () => {
  for (const id of ['en', 'zh', 'hi', 'es', 'fr']) {
    const { body } = await post({ action: 'language', id })
    assert.equal(body.ok, true)
    assert.equal(body.value._lang, id)
    assert.ok(body.value['language.label'])
  }
  for (const id of ['unknown', 'terms/zh', null, {}, '']) {
    const { body } = await post({ action: 'language', id })
    assert.equal(body.ok, false)
    assert.equal(body.error.code, 'BAD_LANGUAGE')
  }
})
