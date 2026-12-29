import { zh } from '../lib/lexicon.js'
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile, mkdtemp, rm } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import vm from 'node:vm'
import { fileURLToPath } from 'node:url'
import { GenesisService } from '../lib/service.js'

const WORKSPACE = path.dirname(fileURLToPath(new URL('..', import.meta.url)))
const SOURCE = await readFile(new URL('../client.js', import.meta.url), 'utf8')

async function tempService() {
  const dataDir = await mkdtemp(path.join(os.tmpdir(), 'genesis-ui-test-'))
  const ctx = { get(name) { if (name === 'workingDirectory') return { defaultDirectory: WORKSPACE } } }
  return { dataDir, service: new GenesisService(ctx, { workspaceDir: WORKSPACE, dataDir }) }
}

/** A tiny stateful React hook runtime: enough to actually render GenesisPage after bootstrap. */
function createHookRuntime(component) {
  const hooks = []
  let cursor = 0
  let pending = []
  let needsRender = false

  const React = {
    createElement(type, props, ...children) { return { type, props: props ?? {}, children } },
    useState(initial) {
      const i = cursor++
      if (!(i in hooks)) hooks[i] = { value: typeof initial === 'function' ? initial() : initial }
      const setter = (next) => {
        const prev = hooks[i].value
        const value = typeof next === 'function' ? next(prev) : next
        if (!Object.is(value, prev)) { hooks[i].value = value; needsRender = true }
      }
      return [hooks[i].value, setter]
    },
    useEffect(fn, deps) {
      const i = cursor++
      const prev = hooks[i]
      const changed = !prev || !prev.deps || deps === undefined || deps.length !== prev.deps.length || deps.some((d, j) => !Object.is(d, prev.deps[j]))
      hooks[i] = { deps: deps === undefined ? undefined : deps.slice(), cleanup: prev?.cleanup ?? null }
      if (changed) pending.push({ i, fn })
    },
    useMemo(fn, deps) {
      const i = cursor++
      const prev = hooks[i]
      const changed = !prev || !prev.deps || deps === undefined || deps.length !== prev.deps.length || deps.some((d, j) => !Object.is(d, prev.deps[j]))
      if (changed) hooks[i] = { deps: deps === undefined ? undefined : deps.slice(), value: fn() }
      return hooks[i].value
    },
    useRef(initial) {
      const i = cursor++
      if (!(i in hooks)) hooks[i] = { current: initial }
      return hooks[i]
    },
  }

  let tree = null
  function paint() {
    cursor = 0
    needsRender = false
    pending = []
    tree = component({ t: translateFromDictionaries })
    const effects = pending
    pending = []
    for (const { i, fn } of effects) {
      if (typeof hooks[i]?.cleanup === 'function') { try { hooks[i].cleanup() } catch {} }
      const cleanup = fn()
      if (hooks[i]) hooks[i].cleanup = typeof cleanup === 'function' ? cleanup : null
    }
  }

  let dict = {}
  function translateFromDictionaries(key) { return dict[key] }

  async function settle(max = 60) {
    let idle = 0
    for (let i = 0; i < max; i++) {
      await new Promise((resolve) => setImmediate(resolve))
      if (needsRender) { paint(); idle = 0 } else if (++idle >= 3) break
    }
    return tree
  }

  return { React, paint, settle, get tree() { return tree }, setDict(value) { dict = value } }
}

function walk(node, visit) {
  if (Array.isArray(node)) { for (const child of node) walk(child, visit); return }
  if (node === null || node === undefined || typeof node !== 'object') return
  visit(node)
  if (Array.isArray(node.children)) for (const child of node.children) walk(child, visit)
  if (node.props?.children !== undefined) walk(node.props.children, visit)
}

function findNodes(tree, pred) {
  const found = []
  walk(tree, (node) => { if (pred(node)) found.push(node) })
  return found
}

function findNode(tree, pred) {
  let found = null
  walk(tree, (node) => { if (found === null && pred(node)) found = node })
  return found
}

async function renderGenesis(bootstrapValue, fetchHandler, localStorage) {
  const calls = []
  const windowObj = { localStorage, __ModuleLoader__: { load(def) { windowObj.loaded = def } }, confirm: () => true, location: { reload() {} } }
  const fetchImpl = async (url, options) => {
    const payload = JSON.parse(options?.body ?? '{}')
    calls.push(payload)
    const value = await (fetchHandler ?? ((p) => { if (p.action === 'bootstrap') return bootstrapValue; throw new Error(`unexpected ${p.action}`) }))(payload)
    return { ok: true, status: 200, json: async () => ({ ok: true, value }) }
  }
  const context = {
    window: windowObj, console, setTimeout, clearTimeout, setInterval, clearInterval, Intl,
    AbortController, AbortSignal, URL, fetch: fetchImpl,
  }
  vm.runInNewContext(SOURCE, context, { filename: 'client.js' })
  const loaded = windowObj.loaded
  assert.ok(loaded)
  const dictionaries = {}
  const registered = []
  // The runtime exists before the client factory (the module destructures React
  // while loading); the component is attached once the slot registration fires.
  let mainComponent = null
  const runtime = createHookRuntime((props) => mainComponent(props))
  const plugin = loaded.factory((name) => {
    if (name === 'react') return runtime.React
    throw new Error(`unexpected browser module: ${name}`)
  })
  const ctx = {
    effect(cb) { return cb() },
    locale: {
      register(ns, value) { dictionaries.en = value.en; return () => {} },
      bind() { return (key) => key },
    },
    slots: {
      inject(_name, cb) { return cb() },
      register(options, component) { registered.push({ options, component }); return () => {} },
    },
  }
  plugin.apply(ctx)
  const main = registered.find((entry) => entry.options.name === 'main')
  assert.ok(main)
  mainComponent = main.component
  runtime.setDict(dictionaries.en)
  runtime.paint()
  await runtime.settle()
  return { runtime, calls, dictionaries, serialized: JSON.stringify(runtime.tree) }
}

test('real component: after bootstrap with a history image, the hero is the user image (and generate does not double render)', async () => {
  const { dataDir, service } = await tempService()
  try {
    // Generate one real shanshui record through the real service plan path (temp dataDir only).
    await service.plan({ prompt: zh.examples.mountain, width: 320, height: 180, seed: 20261223, supersample: 1, style: 'ink' })
    const boot = await service.bootstrap()
    assert.equal(boot.records.length, 1)
    assert.equal(boot.records[0].status, 'done')
    assert.match(String(boot.records[0].image), /images\//)
    const record = boot.records[0]

    let planCalls = 0
    const planSeeds = []
    const fetchHandler = (p) => {
      if (p.action === 'bootstrap') return boot
      if (p.action === 'plan') {
        planCalls++
        planSeeds.push(p.seed)
        if (planCalls === 1) return { record }
        return { record: { ...record, seed: p.seed, gvl: { ...record.gvl, seed: p.seed } } }
      }
      throw new Error(`unexpected ${p.action} (a done plan must not call render again)`)
    }
    const { runtime, calls, serialized } = await renderGenesis(boot, fetchHandler)
    const classes = []
    walk(runtime.tree, (node) => { if (typeof node.props?.className === 'string') classes.push(node.props.className) })
    assert.ok(classes.some((c) => c.includes('gs_simplePage')))
    assert.ok(classes.includes('gs_heroImg'))
    assert.ok(!classes.some((c) => c.includes('gs_exampleTag')))
    assert.ok(!classes.some((c) => c.includes('gs_heroExample')))
    assert.ok(serialized.includes(`asset=image`))
    assert.equal(calls.filter((c) => c.action === 'bootstrap').length, 1)

    const seedInputSelector = (node) => node.type === 'input' && node.props.type === 'number' && node.props.max === 2147483647
    const generateSelector = (node) => String(node.props?.className ?? '').includes('gs_generateBtn')
    const initialSeedInput = findNode(runtime.tree, seedInputSelector)
    assert.ok(initialSeedInput)
    assert.equal(Number(initialSeedInput.props.value), 20261223)
    const initialLock = findNode(runtime.tree, (n) => n.type === 'input' && n.props.type === 'checkbox')
    assert.equal(initialLock.props.checked, false)

    let generate = findNode(runtime.tree, generateSelector)
    assert.ok(generate, 'generate button must exist in the real rendered tree')
    assert.equal(generate.props.disabled, false)
    generate.props.onClick()
    await runtime.settle()
    assert.equal(planCalls, 1)
    assert.equal(calls.filter((c) => c.action === 'render').length, 0, 'a done plan response must not trigger a second render')
    assert.equal(calls.length, 2, 'bootstrap + one plan only')
    // 3.1: every successful landscape click changes the default (unlocked) seed
    const autoSeed = Number(findNode(runtime.tree, seedInputSelector).props.value)
    assert.notEqual(autoSeed, 20261223, 'default landscape generation must rotate seed')
    assert.ok(Number.isInteger(autoSeed) && autoSeed >= 0)

    // Manual seed edit locks the seed; the next generation sends and keeps exactly it.
    findNode(runtime.tree, seedInputSelector).props.onChange({ target: { value: '424242' } })
    await runtime.settle()
    assert.equal(findNode(runtime.tree, seedInputSelector).props.value, 424242)
    assert.equal(findNode(runtime.tree, (n) => n.type === 'input' && n.props.type === 'checkbox').props.checked, true)
    findNode(runtime.tree, generateSelector).props.onClick()
    await runtime.settle()
    assert.equal(planCalls, 2)
    assert.equal(planSeeds[1], 424242)
    assert.equal(Number(findNode(runtime.tree, seedInputSelector).props.value), 424242)
    assert.equal(calls.filter((c) => c.action === 'render').length, 0)
    assert.equal(calls.length, 3, 'bootstrap + two plans only')

    // Round 4 style picker: all 11 real-thumbnail options exist and click changes
    // the state shown in the summary (real component, not a source regex).
    const styleOptions = findNodes(runtime.tree, (n) => String(n.props?.className ?? '').split(' ').includes('gs_styleOption'))
    assert.equal(styleOptions.length, 11)
    assert.equal(new Set(styleOptions.map((n) => n.props['data-style'])).size, 11)
    const pickScifi = styleOptions.find((n) => n.props['data-style'] === 'scifi')
    assert.ok(pickScifi)
    pickScifi.props.onClick({ currentTarget: { closest: () => ({ open: true }) } })
    await runtime.settle()
    const summary = findNode(runtime.tree, (n) => String(n.props?.className ?? '').includes('gs_styleSummary'))
    assert.match(String(summary.props['aria-label'] ?? ''), /Sci-fi concept/)
  } finally { await rm(dataDir, { recursive: true, force: true }) }
})

test('real component: empty history renders the labelled example, never as a generated record', async () => {
  const { dataDir, service } = await tempService()
  try {
    const boot = await service.bootstrap()
    assert.equal(boot.records.length, 0)
    assert.ok(boot.presets.some((p) => p.id === 'snow_lake' && p.thumbnail))
    const { runtime, serialized } = await renderGenesis(boot)
    const classes = []
    walk(runtime.tree, (node) => { if (typeof node.props?.className === 'string') classes.push(node.props.className) })
    assert.ok(classes.some((c) => c.includes('gs_simplePage')))
    assert.ok(classes.some((c) => c.includes('gs_exampleTag')))
    assert.ok(classes.some((c) => c.includes('gs_heroExample')))
    assert.ok(serialized.includes('Example'))
    assert.ok(!serialized.includes('asset=image'))
    assert.ok(serialized.includes('asset=preset'), JSON.stringify(classes))
  } finally { await rm(dataDir, { recursive: true, force: true }) }
})

test('real component: explicit style click persists; history and reload never overwrite it', async () => {
  const { dataDir, service } = await tempService()
  try {
    // create an ink record while the saved (never manually chosen) preference is none
    await service.plan({ prompt: zh.examples.dawnLake, width: 96, height: 64, seed: 8811, supersample: 1, style: 'ink', useExperience: false })
    let boot = await service.bootstrap()
    assert.equal(boot.styleChoice, 'none'); assert.equal(boot.records[0].style, 'ink')
    const fetchHandler = async (p) => {
      if (p.action === 'bootstrap') return boot
      if (p.action === 'style') return service.setStyleChoice(p.style)
      throw new Error(`unexpected ${p.action}`)
    }
    const { runtime } = await renderGenesis(boot, fetchHandler)
    const summary = () => findNode(runtime.tree, (n) => String(n.props?.className ?? '').includes('gs_styleSummary'))
    const initialLabel = boot.styles.find((s) => s.id === 'none').labelEn
    assert.ok(String(summary().props['aria-label']).includes(initialLabel), 'boot + ink history must not become ink')
    // the option handler is a real closure inside GenesisPage; click must reach the host style action
    const opt = findNodes(runtime.tree, (n) => String(n.props?.className ?? '').split(' ').includes('gs_styleOption')).find((n) => n.props['data-style'] === 'watercolor')
    assert.ok(opt)
    opt.props.onClick({ currentTarget: { closest: () => ({ open: true }) } })
    await runtime.settle()
    boot = await service.bootstrap()
    assert.equal(boot.styleChoice, 'watercolor')
    const wcLabel = boot.styles.find((s) => s.id === 'watercolor').labelEn
    assert.ok(String(summary().props['aria-label']).includes(wcLabel))
    // "reload": fresh boot still uses saved choice although the sole history record is ink
    const reloaded = await renderGenesis(boot, async (p) => { if (p.action === 'bootstrap') return boot; throw new Error('unexpected reload action') })
    const summary2 = () => findNode(reloaded.runtime.tree, (n) => String(n.props?.className ?? '').includes('gs_styleSummary'))
    assert.ok(String(summary2().props['aria-label']).includes(wcLabel))
    // "history view": click the ink history card; style must stay watercolor
    const rec = findNode(reloaded.runtime.tree, (n) => String(n.props?.className ?? '').split(' ').includes('gs_histItem'))
    assert.ok(rec)
    rec.props.onClick(); await reloaded.runtime.settle()
    assert.ok(String(summary2().props['aria-label']).includes(wcLabel))
  } finally { await rm(dataDir, { recursive: true, force: true }) }
})

test('real component: a no-image error does not show the snow-lake example in the result position', async () => {
  const { dataDir, service } = await tempService()
  try {
    const boot = await service.bootstrap()
    boot.records = [{
      id: 'err-condition-1', prompt: 'conditional draft', width: 96, height: 64, seed: 1, supersample: 1,
      createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(), seconds: 0,
      rating: 0, favorite: false, status: 'error', error: 'expression failed: invalid syntax (<string>, line 1)',
      errorStage: 'validate', errorCode: 'RENDER_FAILED', source: 'prompt', presetId: null,
      image: null, imageBytes: null, imageRev: 0, planner: null, versions: [], gvl: null,
    }]
    const { runtime, serialized } = await renderGenesis(boot)
    const classes = []
    walk(runtime.tree, (node) => { if (typeof node.props?.className === 'string') classes.push(node.props.className) })
    assert.ok(classes.some((c) => c.includes('gs_simpleError')))
    assert.ok(!classes.some((c) => c.includes('gs_heroExample')))
    assert.ok(!classes.some((c) => c.includes('gs_exampleTag')))
    assert.ok(serialized.includes('invalid syntax'))
  } finally { await rm(dataDir, { recursive: true, force: true }) }
})

test('real component: rendered retry button calls host retry once on a prompt-source record and gets same-GVL repair', async () => {
  const { dataDir, service } = await tempService()
  try {
    const edgeSpec={gvl:'1.1',canvas:{width:160,height:100,background:'#9bb0c0',supersample:1},seed:0,layers:[
      {type:'gradient',direction:'vertical',stops:[[0,'#c6d6df'],[1,'#e8e3d7']]},
      {type:'sdf',id:'focus',sdf:'sd_circle(x,y,80,35,13)',fill:'#eb7a34'},
      {type:'group',name:'ground',target:{center:[.5,.40],width:1.0,priority:'background'},layers:[{type:'sdf',id:'floor',sdf:'sd_box(x,y,80,85,80,15)',fill:'#26323c'}]}]}
    const rec=await service.render({gvl:edgeSpec,prompt:'small orange circle and ground at dusk',width:160,height:100,seed:0,supersample:1,style:'none',useExperience:false})
    service.state.records.find(x=>x.id===rec.id).source='prompt'
    const preRetry=structuredClone(service.state.records.find(x=>x.id===rec.id).gvl)
    const boot=await service.bootstrap()
    let retryCalls=0, retryPromise=null
    const fetchHandler=(p)=>{
      if(p.action==='bootstrap') return boot
      if(p.action==='retry'){ retryCalls++; retryPromise=service.retry(p.id); return retryPromise.then(record=>({record})) }
      throw new Error('unexpected '+p.action)
    }
    const { runtime, calls }=await renderGenesis(boot,fetchHandler)
    const hasRetryLabel=(n)=>JSON.stringify(n.children??[]).includes('Re-render')
    const button=findNode(runtime.tree,(n)=>n.type==='button' && String(n.props?.className??'').includes('gs_btn') && hasRetryLabel(n))
    assert.ok(button,'real retry button must be rendered')
    button.props.onClick()
    for(let i=0;i<240 && !retryPromise;i++) await new Promise((r)=>setTimeout(r,25))
    assert.ok(retryPromise,'retry button must reach the host action retry exactly once')
    const repaired=await retryPromise
    await runtime.settle(120)
    assert.equal(retryCalls,1); assert.equal(calls.filter(c=>c.action==='retry').length,1)
    assert.equal(repaired.gvl.layers[2].target,undefined)
    assert.ok(repaired.edgeEnvironmentRepairs?.some(e=>e.accepted===true))
    assert.equal(repaired.previewRecheck.trigger,'retry')
    assert.ok(repaired.versions.some(v=>JSON.stringify(v.gvl)===JSON.stringify(preRetry)))
  } finally { await rm(dataDir, { recursive: true, force: true }) }
})

test('language changes keep the draft, remember the choice and never generate', async () => {
  const { dataDir, service } = await tempService()
  try {
    const boot = await service.bootstrap()
    const packs = {}
    for (const id of ['en', 'zh', 'hi', 'es', 'fr']) {
      packs[id] = JSON.parse(await readFile(new URL('../locale/' + id + '.json', import.meta.url), 'utf8')).messages
    }
    const prefs = new Map()
    const storage = { setItem: (k, v) => prefs.set(k, v), getItem: (k) => prefs.get(k) ?? null }
    const handler = (p) => {
      if (p.action === 'bootstrap') return boot
      assert.equal(p.action, 'language')
      return packs[p.id]
    }
    const { runtime, calls } = await renderGenesis(boot, handler, storage)
    const select = (rt) => findNode(rt.tree, n => n.props?.['data-language'] === true)
    const prompt = () => findNode(runtime.tree, n => n.type === 'textarea' && n.props?.maxLength)
    assert.equal(select(runtime).props.value, 'en')
    assert.deepEqual(calls.map(c => c.action), ['bootstrap'])
    const draft = 'A small lake under the stars'
    prompt().props.onChange({ target: { value: draft } })
    await runtime.settle()
    for (const id of ['zh', 'hi', 'es', 'fr', 'en', 'fr']) {
      select(runtime).props.onChange({ target: { value: id } })
      await runtime.settle()
      assert.equal(select(runtime).props.value, id)
      assert.equal(runtime.tree.props.lang, id)
      assert.equal(select(runtime).props['aria-label'], packs[id]['language.label'])
      assert.ok(JSON.stringify(runtime.tree).includes(packs[id]['studio.exampleLabel']))
      assert.equal(prompt().props.value, draft)
    }
    assert.deepEqual(calls.map(c => c.action), ['bootstrap', 'language', 'language', 'language', 'language'])
    const next = await renderGenesis(boot, handler, storage)
    assert.equal(select(next.runtime).props.value, 'fr')
    assert.equal(select(next.runtime).props['aria-label'], packs.fr['language.label'])
    packs.fr = { _lang: 'fr' }
    const fallback = await renderGenesis(boot, handler, storage)
    assert.equal(select(fallback.runtime).props.value, 'en')
    assert.ok(JSON.stringify(fallback.runtime.tree).includes(packs.en['language.error']))
    assert.equal(prefs.get('genesis.studio.language.v1'), 'en')
  } finally { await rm(dataDir, { recursive: true, force: true }) }
})
