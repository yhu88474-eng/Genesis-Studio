import test from 'node:test'
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { readFile, readdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  DEFAULTS,
  MAX_HISTORY,
  PLAN_SYSTEM_PROMPT,
  RENDER_STYLES,
  buildPlanUserMessage,
  gvlOutputSize,
  gvlLabel,
  normalizeGvl,
  normalizeRenderStyle,
  postFixSuggestions,
  applyPostFixSuggestions,
  normalizeSettings,
  normalizeUsage,
  parseGvlText,
  pickHistoryEvictions,
  settingsOfGvl,
  stableStringify,
} from '../lib/gvl.js'
import { formatReferenceContext, selectReferences, sanitizeReference } from '../lib/reference.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const workspace = path.resolve(here, '..', '..')
const phase4 = path.join(workspace, 'project-genesis', 'experiments', 'phase4')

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

test('normalizeSettings fills defaults and validates ranges', () => {
  assert.deepEqual(normalizeSettings({}), { ...DEFAULTS })
  assert.deepEqual(
    normalizeSettings({ seed: 5, width: 96, height: 64, supersample: 1 }),
    { seed: 5, width: 96, height: 64, supersample: 1 },
  )
  assert.throws(() => normalizeSettings({ width: 1 }), /64–1536/)
  assert.throws(() => normalizeSettings({ height: 5000 }), /64–1536/)
  assert.throws(() => normalizeSettings({ supersample: 3 }), /1 or 2/)
  assert.throws(() => normalizeSettings({ seed: -1 }), /seed/)
  assert.throws(() => normalizeSettings({ width: 10.5 }), /integer/)
  assert.equal(normalizeSettings({ seed: '42' }).seed, 42)
})

test('normalizeGvl accepts a spec string and applies UI overrides', () => {
  const spec = normalizeGvl(TINY, { seed: 99, width: 128, height: 72, supersample: 2 })
  assert.equal(spec.seed, 99)
  assert.equal(spec.canvas.width, 128)
  assert.equal(spec.canvas.height, 72)
  assert.equal(spec.canvas.supersample, 2)
  assert.equal(spec.name, 'tiny-test')
  assert.deepEqual(settingsOfGvl(spec), { seed: 99, width: 128, height: 72, supersample: 2 })
  // the caller's object is not mutated
  assert.equal(TINY.seed, 7)
  assert.equal(TINY.canvas.width, 96)
  // a string form is accepted
  assert.equal(normalizeGvl(JSON.stringify(TINY)).seed, 7)
  assert.equal(gvlLabel(spec), 'tiny-test')
})

test('normalizeGvl rejects malformed specs before spending a render', () => {
  assert.throws(() => normalizeGvl(null), /JSON object/)
  assert.throws(() => normalizeGvl({ ...TINY, gvl: '2.0' }), /"gvl": "1.0"/)
  assert.throws(() => normalizeGvl({ ...TINY, canvas: undefined }), /canvas/)
  assert.throws(() => normalizeGvl({ ...TINY, layers: 'nope' }), /layers/)
  assert.throws(() => normalizeGvl({ ...TINY, layers: [{}] }), /type/)
  assert.throws(() => normalizeGvl({ ...TINY, post: {} }), /post/)
  assert.throws(() => normalizeGvl('{not json'), /Invalid GVL JSON/)
  assert.throws(() => normalizeGvl({ ...TINY, layers: Array.from({ length: 161 }, () => ({ type: 'solid' })) }), /Too many layers/)
})

test('aspect-safe fit keeps the design canvas and maps output size; style ids are validated', () => {
  assert.equal(RENDER_STYLES.length, 11)
  assert.equal(normalizeRenderStyle('woodcut'), 'woodcut')
  assert.throws(() => normalizeRenderStyle('oil-paint'), /Unknown style/)
  const fitted = normalizeGvl(TINY, { width: 128, height: 128, fit: true, style: 'pixel' })
  assert.deepEqual(fitted.canvas, { width: 96, height: 64, background: '#102030', supersample: 1 })
  assert.deepEqual(fitted.fit, { width: 128, height: 128, mode: 'contain' })
  assert.equal(fitted.render_style, 'pixel')
  assert.deepEqual(gvlOutputSize(fitted), { width: 128, height: 128 })
  assert.deepEqual(settingsOfGvl(fitted), { seed: 7, width: 128, height: 128, supersample: 1 })
  const unfitted = normalizeGvl(fitted, { width: 128, height: 72, fit: false })
  assert.equal(unfitted.fit, undefined)
  assert.equal(unfitted.canvas.width, 128)
  assert.equal(settingsOfGvl(unfitted).height, 72)
})

test('reference experience is whitelisted, style-aware and limited to three', async () => {
  const pack = JSON.parse(await readFile(path.join(workspace, 'project-genesis', 'data', 'reference_pack.json'), 'utf8'))
  const refs = selectReferences(pack, 'Minimal woodcut poster with a pine at left and red moon at right', 'woodcut', 3)
  assert.ok(refs.length <= 3)
  assert.ok(refs.some((ref) => ref.id === 'ref.tech.edge-hatch'))
  const text = formatReferenceContext(refs)
  assert.match(text, /Reference techniques/)
  assert.match(text, /Do not copy/)
  for (const ref of refs) {
    assert.deepEqual(Object.keys(sanitizeReference(ref)).sort(), Object.keys(ref).sort())
    for (const key of Object.keys(ref)) assert.ok(['id', 'kind', 'title', 'tags', 'guidance', 'origin', 'styles'].includes(key))
    assert.equal(JSON.stringify(ref).includes('evidence'), false)
    assert.equal(JSON.stringify(ref).includes('project-genesis'), false)
    assert.equal(JSON.stringify(ref).includes('"image"'), false)
  }
  assert.equal(formatReferenceContext([]), '')
  assert.equal(selectReferences(pack, 'nothing relevant xyz', 'none', 3).length, 3)
})

test('low-contrast suggestion is explicit and never mutates the input', () => {
  const spec = { ...TINY, post: [{ type: 'contrast', amount: 0.04 }] }
  const suggestions = postFixSuggestions(spec)
  assert.equal(suggestions.length, 1)
  assert.equal(suggestions[0].from, 0.04)
  assert.equal(suggestions[0].to, 1.0)
  assert.equal(spec.post[0].amount, 0.04)
  const fixed = applyPostFixSuggestions(spec, suggestions)
  assert.equal(fixed.spec.post[0].amount, 1.0)
  assert.equal(spec.post[0].amount, 0.04)
})

test('parseGvlText tolerates fences, prose, comments and trailing commas', () => {
  assert.deepEqual(parseGvlText(JSON.stringify(TINY)), TINY)
  assert.deepEqual(parseGvlText('```json\n' + JSON.stringify(TINY, null, 2) + '\n```'), TINY)
  assert.deepEqual(parseGvlText('Sure, here is the scene:\n' + JSON.stringify(TINY) + '\nHope it helps.'), TINY)
  const noisy = '// note\n{\n  "gvl": "1.0",\n  "canvas": {"width": 96, "height": 64,},\n  "layers": [],\n}\n'
  assert.deepEqual(parseGvlText(noisy), { gvl: '1.0', canvas: { width: 96, height: 64 }, layers: [] })
  assert.deepEqual(parseGvlText('```\n' + JSON.stringify({ gvl: '1.0', canvas: {}, layers: [] }) + '\n```').gvl, '1.0')
  assert.throws(() => parseGvlText('I cannot do that.'), /returned invalid GVL JSON/)
  assert.throws(() => parseGvlText(''), /empty response/)
  assert.throws(() => parseGvlText(undefined), /no text/)
  assert.throws(() => parseGvlText('{"gvl": '), /returned invalid GVL JSON/)
})

test('normalizeUsage keeps known counters and fills totalTokens', () => {
  assert.equal(normalizeUsage(null), null)
  assert.equal(normalizeUsage({}), null)
  assert.deepEqual(normalizeUsage({ inputTokens: 10, outputTokens: 20, junk: 'x' }), {
    inputTokens: 10, outputTokens: 20, totalTokens: 30,
  })
  assert.deepEqual(normalizeUsage({ inputTokens: 1, outputTokens: 2, totalTokens: 99, cacheReadTokens: 4 }), {
    inputTokens: 1, outputTokens: 2, totalTokens: 99, cacheReadTokens: 4,
  })
})

test('stableStringify ignores key order', () => {
  assert.equal(stableStringify({ b: 1, a: [1, { d: 2, c: 3 }] }), stableStringify({ a: [1, { c: 3, d: 2 }], b: 1 }))
  assert.notEqual(stableStringify(TINY), stableStringify({ ...TINY, seed: 8 }))
})

test('the planning prompt includes the grammar and the user settings', () => {
  for (const token of ['gradient', 'field', 'sdf', 'stars', 'text', 'raycast3d', 'post', 'smoothstep', 'sd_circle', 'fbm', 'supersample', 'Output only']) {
    assert.ok(PLAN_SYSTEM_PROMPT.includes(token), `prompt should mention ${token}`)
  }
  const message = buildPlanUserMessage({ prompt: 'snowy mountains and a lake', width: 128, height: 96, seed: 5, supersample: 1 })
  assert.match(message, /snowy mountains and a lake/)
  assert.match(message, /128×96/)
  assert.match(message, /seed 5/)
  assert.match(message, /supersample 1/)
})

test('all eight Phase 4 presets pass normalizeGvl', { skip: !existsSync(phase4) }, async () => {
  const entries = await readdir(phase4, { withFileTypes: true })
  const scenes = []
  for (const entry of entries) {
    if (!entry.isDirectory()) continue
    const file = path.join(phase4, entry.name, 'scene.gvl.json')
    if (!existsSync(file)) continue
    const scene = JSON.parse(await readFile(file, 'utf8'))
    const normalized = normalizeGvl(scene)
    assert.equal(normalized.seed, scene.seed)
    assert.equal(normalized.canvas.width, scene.canvas.width)
    scenes.push(entry.name)
  }
  assert.equal(scenes.length, 8)
  assert.deepEqual(scenes.sort(), [
    '01_watch', '02_glass', '03_sunset_ocean', '04_forest', '05_rain_city', '06_sports_car', '07_snow_lake', '08_interior',
  ])
})

test('pickHistoryEvictions removes the OLDEST non-favourite successful records', () => {
  assert.equal(MAX_HISTORY, 300)
  const records = Array.from({ length: 305 }, (_, i) => ({
    id: `old-${String(i).padStart(4, '0')}`,
    status: 'done',
    favorite: false,
    createdAt: new Date(Date.UTC(2026, 0, 1) + i * 60000).toISOString(),
  })).reverse() // newest first, like state.records
  // protect the oldest (favourite) and the second oldest (failed): both stay.
  records[records.length - 1].favorite = true
  records[records.length - 2].status = 'error'
  const evict = pickHistoryEvictions(records, MAX_HISTORY)
  // The 305 array includes one failure; only 304 are finished. New cap counts
  // finished works only => overflow 4 (and the newest is protected).
  assert.equal(evict.length, 4)
  assert.deepEqual([...evict].sort(), ['old-0002', 'old-0003', 'old-0004', 'old-0005'])
  // newest records are never chosen while older eligible records exist
  assert.equal(evict.includes('old-0304'), false)
  assert.equal(evict.includes('old-0000'), false)
  // nothing to do at or under the limit
  assert.deepEqual(pickHistoryEvictions(records.slice(0, 300), 300), [])
  // only eligible records are removed, even when that leaves the list over the limit
  const allProtected = records.map((r) => ({ ...r, favorite: true }))
  assert.deepEqual(pickHistoryEvictions(allProtected, 300), [])
})

test('finished-work cap ignores failures and drafts, protects newest and favourites', () => {
  const mk = (id, status, i, favorite = false) => ({
    id, status, favorite, createdAt: new Date(Date.UTC(2026, 0, 1) + i * 60000).toISOString(),
  })
  // newest first: 1 fresh success, 10 failures, 300 older successes => 301 finished
  const records = [mk('newest', 'done', 400), ...Array.from({ length: 10 }, (_, i) => mk(`fail-${i}`, 'error', 390 + i))]
    .concat(Array.from({ length: 300 }, (_, i) => mk(`old-${i}`, 'done', i)))
  const evict = pickHistoryEvictions(records, 300)
  assert.equal(evict.length, 1)
  assert.equal(evict[0], 'old-0')
  assert.equal(evict.includes('newest'), false)
  assert.equal(evict.some((id) => id.startsWith('fail-')), false)
  // 300 failures plus one new success: zero finished works over the cap.
  const failHeavy = [mk('newest2', 'done', 10000), ...Array.from({ length: 300 }, (_, i) => mk(`f-${i}`, 'error', i))]
  assert.deepEqual(pickHistoryEvictions(failHeavy, 300), [])
})

test('prompt vocabulary remains independent of the selected interface', async () => {
  const { zh } = await import('../lib/lexicon.js')
  const { analyzeHumanPlanRequirements, parseCompositionDirectives } = await import('../lib/gvl.js')
  const carrier = analyzeHumanPlanRequirements(zh.examples.carry)
  assert.equal(carrier.requiresFigure, true)
  assert.equal(carrier.requiresHold, true)
  assert.equal(carrier.holdHandCount, 2)
  const pair = analyzeHumanPlanRequirements(zh.examples.shoulders)
  assert.equal(pair.minFigures, 2)
  assert.ok(pair.contactParts.includes('shoulder'))
  for (const text of [zh.examples.composition, 'a watch @{watch|center=0.5,0.5|width=0.4|focus=primary}']) {
    const { directives: [target] } = parseCompositionDirectives(text)
    assert.deepEqual(target.center, [0.5, 0.5])
    assert.equal(target.width, 0.4)
    assert.equal(target.priority, 'primary')
  }
})
