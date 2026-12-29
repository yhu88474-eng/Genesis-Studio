import { zh, zhLabels } from './lexicon.js'
/**
 * Genesis host service: owns the workspace data directory, the Python render
 * bridge, the DeepSeek-account GVL planner call, and the durable record state.
 */
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, writeFileSync, copyFileSync } from 'node:fs'
import { promises as fsp } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import crypto from 'node:crypto'
import {
  DEFAULTS,
  GenesisError,
  GVL_VERSION,
  PLANNER_PROTOCOL_VERSION,
  MAX_HISTORY,
  MAX_PLAN_CHARS,
  MAX_PROMPT_CHARS,
  PLAN_SYSTEM_PROMPT,
  RENDER_STYLES,
  RENDER_STYLE_IDS,
  buildPlanUserMessage,
  buildLandscapeGvl,
  parseCompositionDirectives,
  applyCompositionDirectives,
  cloneJson,
  errorInfo,
  gvlLabel,
  gvlOutputSize,
  isPlainObject,
  isLandscapePrompt,
  wasLegacyFreeLandscape,
  CREATION_MODES,
  CREATION_MODE_IDS,
  normalizeCreationMode,
  applyCreationModeToSpec,
  PLAN_STRUCTURE_VERSION,
  quietMarginForPrompt,
  normalizeGvl,
  normalizePrompt,
  normalizeRenderStyle,
  normalizeSettings,
  normalizeUsage,
  parseGvlText,
  pickHistoryEvictions,
  postFixSuggestions,
  applyPostFixSuggestions,
  settingsOfGvl,
  stableStringify,
} from './gvl.js'
import { formatReferenceContext, selectReferences, describeReferenceSelection } from './reference.js'
import { normalizeSceneSpec, compileScenePlan, repairPlannedContainers, evaluateHumanPlanContract } from './sceneGuard.js'

export const ROUTE_PATH = '/api/genesis'
export const DATA_SUBPATH = path.join('project-genesis', 'experiments', 'phase8', 'plugin-data')

/** The eight verified Phase 4 presets. Files stay in their Phase 4 folders. */
export const PRESET_DEFS = [
  { id: 'watch', dir: '01_watch', labelZh: zhLabels['preset.watch'], labelEn: 'Steel watch' },
  { id: 'glass', dir: '02_glass', labelZh: zhLabels['preset.glass'], labelEn: 'Glass of water' },
  { id: 'sunset', dir: '03_sunset_ocean', labelZh: zhLabels['preset.sunset'], labelEn: 'Sunset sea' },
  { id: 'forest', dir: '04_forest', labelZh: zhLabels['preset.forest'], labelEn: 'Misty forest' },
  { id: 'rain_city', dir: '05_rain_city', labelZh: zhLabels['preset.rain_city'], labelEn: 'Rainy city' },
  { id: 'sports_car', dir: '06_sports_car', labelZh: zhLabels['preset.sports_car'], labelEn: 'Sports car' },
  { id: 'snow_lake', dir: '07_snow_lake', labelZh: zhLabels['preset.snow_lake'], labelEn: 'Snow lake' },
  { id: 'interior', dir: '08_interior', labelZh: zhLabels['preset.interior'], labelEn: 'Interior' },
]

const STATE_VERSION = 1
function nowIso() {
  return new Date().toISOString()
}

function secondsSince(start) {
  return Math.round((Date.now() - start) / 10) / 100
}

function positiveInt(value, fallback) {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? Math.round(value) : fallback
}

function trimOutput(text, max = 700) {
  const value = (text ?? '').trim()
  return value.length <= max ? value : `${value.slice(-max)}`
}

function pngDimensions(buffer) {
  if (buffer.length < 24 || buffer[0] !== 0x89 || buffer.toString('ascii', 1, 4) !== 'PNG') {
    throw new Error('Expected a PNG output file.')
  }
  return { width: buffer.readUInt32BE(16), height: buffer.readUInt32BE(20) }
}

function has3dFigureSpec(spec) {
  const walk = (ls) => { for (const l of Array.isArray(ls) ? ls : []) {
    if (!l || typeof l !== 'object') continue
    if (l.type === 'figure' && String(l.renderer ?? '').toLowerCase().startsWith('blender')) return true
    if (l.type === 'group' && walk(l.layers)) return true
  } return false }
  return walk(spec?.layers)
}

function promptExplicitlyFlat(prompt) {
  const text = String(prompt ?? '').replace(new RegExp(zh.scene.excludeFlat, 'gi'), '')
  return new RegExp(zh.scene.flat, 'i').test(text)
}

function creationModeFigureCount(spec) {
  let n = 0
  const walk = (ls) => { for (const l of Array.isArray(ls) ? ls : []) {
    if (!l || typeof l !== 'object') continue
    if (l.type === 'figure') n++
    if (l.type === 'group') walk(l.layers)
  } }
  walk(spec?.layers)
  return n
}

/** Truthful mode report, written after every render. Missing Blender/3D
 * subjects are labelled, never converted to a silent success. */
function creationModeReport(spec, requested, backends) {
  if (!requested) return null
  const figs = creationModeFigureCount(spec)
  const bs = Array.isArray(backends) ? backends : []
  if (figs === 0) {
    if (requested === 'paint2d') return { requested, applied: true, actual: 'paint2d', note: 'No figures. Rendered the landscape or object in 2D.' }
    return { requested, applied: false, actual: 'paint2d', note: 'No 3D subjects. Rendered in 2D without 3D assistance.' }
  }
  if (requested === 'paint2d') {
    const bad = bs.filter((b) => b?.fallback === true || b?.actual !== 'paint2d')
    return { requested, applied: bad.length === 0, actual: bad.length === 0 ? 'paint2d' : 'fallback/mixed', note: bad.length === 0 ? 'All figures painted in 2D with paint2d.' : 'Some layers fell back from paint2d. See figureBackends.', background2d: true }
  }
  if (requested === 'assist3d') {
    const ok = bs.filter((b) => b?.requested === 'assist3d' && b?.actual === 'paint2d' && !b?.fallback && b?.reference3d === 'blender3d')
    if (ok.length === figs && figs > 0) return { requested, applied: true, actual: 'paint2d-with-blender-reference', reference3d: 'blender3d', note: 'Blender supplied pose, outline and shading references. Final pixels were painted in 2D.', background2d: true }
    return { requested, applied: false, actual: 'paint2d', note: 'Incomplete Blender references. Fell back to paint2d.', background2d: true }
  }
  const ok = bs.filter((b) => b?.requested === 'blender' && b?.actual === 'blender3d' && !b?.fallback)
  if (ok.length === figs && figs > 0) return { requested, applied: true, actual: 'blender3d-figures+2d-background', reference3d: 'blender3d', background2d: true, note: 'Blender rendered the figures in 3D against a 2D background.' }
  return { requested, applied: false, actual: 'fallback/mixed', background2d: true, note: 'Blender did not finish every figure. See figureBackends for fallbacks.' }
}

function mark3dContactUnverified(check) {
  if (!check?.requirements?.requiresPartContact) return check
  check.actualChecked = false
  check.satisfied = false
  check.issues = [...new Set([...(check.issues ?? []), 'contact-3d-mask-unverified'])]
  check.issueMessages = [...(check.issueMessages ?? []), 'Blender rendered the image in 3D. 2D joint masks cannot verify contact in the final image.']
  check.actualMask3d = false
  if (Array.isArray(check.actualConnections)) for (const it of check.actualConnections) {
    if (it && it.target_scope) { it.connected = false; it.status = 'unverified-3d-mask'; it.mask_basis = '2d-joint-mask-not-used-for-3d' }
  }
  return check
}

function normalizeStoredRecord(input) {
  const record = { ...input }
  record.rating = typeof record.rating === 'number' && Number.isFinite(record.rating)
    ? Math.min(100, Math.max(0, Math.round(record.rating))) : 0
  record.favorite = record.favorite === true
  record.versions = Array.isArray(record.versions)
    ? record.versions.filter((v) => isPlainObject(v) && isPlainObject(v.gvl))
    : []
  record.imageRev = Number.isInteger(record.imageRev) ? record.imageRev : 0
  record.status = record.status === 'done' || record.status === 'draft' ? record.status : 'error'
  if (record.gvl === undefined) record.gvl = null
  if (record.error === undefined) record.error = null
  if (record.prompt === undefined) record.prompt = ''
  if (record.seconds === undefined) record.seconds = 0
  if (record.createdAt === undefined) record.createdAt = nowIso()
  if (record.updatedAt === undefined) record.updatedAt = record.createdAt
  return record
}

const MODEL_BLEND_ALIASES = Object.freeze({ soft: 'normal', 'soft-light': 'overlay', soft_light: 'overlay', softlight: 'overlay' })

/** Models sometimes write blend:"soft" for a gentle opacity. Accept aliases
 * only in a newly planned model GVL; manual GVL stays exact/predictable. */
function normalizeModelBlendAliases(spec) {
  const fixes = []
  if (!isPlainObject(spec)) return fixes
  const walk = (layers) => {
    if (!Array.isArray(layers)) return
    for (const layer of layers) {
      if (!isPlainObject(layer)) continue
      if (typeof layer.blend === 'string') {
        const key = layer.blend.trim().toLowerCase()
        if (MODEL_BLEND_ALIASES[key] && key !== MODEL_BLEND_ALIASES[key]) {
          fixes.push({ id: String(layer.id ?? layer.name ?? 'layer'), from: layer.blend, to: MODEL_BLEND_ALIASES[key] })
          layer.blend = MODEL_BLEND_ALIASES[key]
        }
      }
      if (Array.isArray(layer.layers)) walk(layer.layers)
    }
  }
  walk(spec.layers)
  return fixes
}

export class GenesisService {
  constructor(ctx, config = {}) {
    this.ctx = ctx
    this.config = isPlainObject(config) ? config : {}
    this.provider = typeof this.config.provider === 'string' && this.config.provider !== ''
      ? this.config.provider : 'deepseek-account'
    this.model = typeof this.config.model === 'string' && this.config.model !== ''
      ? this.config.model : 'deepseek-flash'
    this.planTimeoutMs = positiveInt(this.config.planTimeoutMs, 120000)
    this.renderTimeoutMs = positiveInt(this.config.renderTimeoutMs, 120000)
    // The real DeepSeek adapter defaults to "high" reasoning when omitted.
    // At 6000 total tokens that burned the whole budget without text (the
    // round-1 PLAN_EMPTY failure). Use a low effort for this one-shot planner
    // and allow enough output for a GVL document.
    this.reasoningEffort = ['off', 'low', 'high', 'max'].includes(this.config.reasoningEffort)
      ? this.config.reasoningEffort : 'low'
    this.maxTokens = positiveInt(this.config.maxTokens, 6000)
    this._ready = null
    this._busy = false
    this._queue = Promise.resolve()
    this.recoveryNotice = null
  }

  // ---------------------------------------------------------------- bootstrap

  async ready() {
    if (this._ready === null) this._ready = this.#init()
    return this._ready
  }

  async #init() {
    this.workspace = this.#findWorkspace()
    const configuredData = typeof this.config.dataDir === 'string' && this.config.dataDir.trim() !== ''
      ? this.config.dataDir.trim() : null
    this.dataDir = configuredData === null
      ? path.join(this.workspace, DATA_SUBPATH)
      : path.resolve(this.workspace, configuredData)
    this.imagesDir = path.join(this.dataDir, 'images')
    this.tmpDir = path.join(this.dataDir, 'tmp')
    this.archiveDir = path.join(this.dataDir, 'archive')
    this.statePath = path.join(this.dataDir, 'state.json')
    await fsp.mkdir(this.imagesDir, { recursive: true })
    await fsp.mkdir(this.tmpDir, { recursive: true })
    await fsp.mkdir(this.archiveDir, { recursive: true })
    this.referencePack = { version: 1, entries: [] }
    try {
      const raw = await fsp.readFile(path.join(this.workspace, 'project-genesis', 'data', 'reference_pack.json'), 'utf8')
      const parsed = JSON.parse(raw)
      if (Array.isArray(parsed?.entries)) this.referencePack = parsed
    } catch { /* optional reference pack */ }
    this.pythonPathEnv = [
      path.join(this.workspace, 'project-genesis', 'src'),
      process.env.PYTHONPATH,
    ].filter(Boolean).join(path.delimiter)

    const python = this.#resolvePython()
    this.python = python.path
    this.pythonAvailable = python.available
    this.pythonProbe = python.probe

    this.state = await this.#loadState()
    return this
  }

  #findWorkspace() {
    const candidates = []
    const push = (value) => {
      if (typeof value !== 'string' || value.trim() === '') return
      let current = path.resolve(value)
      for (let i = 0; i < 5; i++) {
        candidates.push(current)
        const parent = path.dirname(current)
        if (parent === current) break
        current = parent
      }
    }
    push(this.config.workspaceDir)
    try {
      const workingDirectory = this.ctx.get('workingDirectory')
      push(workingDirectory?.defaultDirectory)
    } catch { /* optional service */ }
    push(process.env.DSH_WORKSPACE)
    push(process.env.GENESIS_WORKSPACE)
    push(process.cwd())
    push(path.join(os.homedir(), 'Documents', 'deepseek-harness', 'default-workspace'))
    const unique = [...new Set(candidates)]
    const isWorkspace = (dir) => existsSync(path.join(dir, 'project-genesis', 'src', 'genesis_engine', '__main__.py'))
    const match = unique.find(isWorkspace)
    if (match !== undefined) return match
    const existing = unique.find((dir) => existsSync(dir))
    return existing ?? process.cwd()
  }

  #resolvePython() {
    const candidates = []
    for (const value of [this.config.pythonPath, process.env.GENESIS_PYTHON]) {
      if (typeof value === 'string' && value.trim() !== '') candidates.push(path.resolve(value))
    }
    candidates.push(path.join(
      os.homedir(), '.dsh', 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'bin', 'python3',
    ))
    for (const candidate of candidates) {
      if (existsSync(candidate)) return this.#probePython(candidate)
    }
    for (const dir of (process.env.PATH ?? '').split(path.delimiter)) {
      const candidate = path.join(dir, 'python3')
      if (existsSync(candidate)) return this.#probePython(candidate)
    }
    return { path: candidates[candidates.length - 1], available: false, probe: 'Python interpreter not found' }
  }

  #probePython(candidate) {
    try {
      const result = spawnSync(candidate, ['-c', 'import numpy, PIL; print("numpy", numpy.__version__, "Pillow", PIL.__version__)'], {
        encoding: 'utf8',
        timeout: 15000,
        env: { ...process.env, PYTHONPATH: this.pythonPathEnv },
      })
      if (result.status === 0) return { path: candidate, available: true, probe: trimOutput(result.stdout, 120) }
      return { path: candidate, available: false, probe: trimOutput(result.stderr || result.error?.message || 'Python probe failed', 300) }
    } catch (error) {
      return { path: candidate, available: false, probe: trimOutput(error?.message ?? String(error), 300) }
    }
  }

  async #loadState() {
    const fallback = { version: STATE_VERSION, createdAt: nowIso(), updatedAt: nowIso(), records: [], styleChoice: 'none' }
    let raw
    try {
      raw = await fsp.readFile(this.statePath, 'utf8')
    } catch (error) {
      if (error?.code === 'ENOENT') return fallback
      throw error
    }
    let parsed
    try {
      parsed = JSON.parse(raw)
      if (!isPlainObject(parsed) || !Array.isArray(parsed.records)) throw new Error('Invalid state.json structure')
    } catch (error) {
      const quarantine = path.join(this.dataDir, `state.corrupt-${Date.now()}.json`)
      let quarantineFile = null
      try {
        await fsp.rename(this.statePath, quarantine)
        quarantineFile = path.basename(quarantine)
        console.warn(`[dsh-genesis] Could not read state.json (${error.message}). Preserved it at ${quarantine}`)
      } catch { /* keep going with empty state */ }
      this.recoveryNotice = { quarantineFile, message: error.message, at: nowIso() }
      return fallback
    }
    const seen = new Set()
    const records = []
    for (const item of parsed.records) {
      if (!isPlainObject(item) || typeof item.id !== 'string' || !/^[a-z0-9-]{4,80}$/.test(item.id)) continue
      if (seen.has(item.id)) continue
      seen.add(item.id)
      records.push(normalizeStoredRecord(item))
    }
    const styleChoice = RENDER_STYLE_IDS.includes(parsed.styleChoice) ? parsed.styleChoice : 'none'
    return { ...fallback, ...parsed, version: STATE_VERSION, records, styleChoice }
  }

  async #save() {
    this.state.updatedAt = nowIso()
    const temp = `${this.statePath}.tmp-${process.pid}-${crypto.randomBytes(4).toString('hex')}`
    await fsp.writeFile(temp, `${JSON.stringify(this.state, null, 2)}\n`, 'utf8')
    await fsp.rename(temp, this.statePath)
  }

  async bootstrap() {
    await this.ready()
    const presets = await this.#presetList()
    let starterGvl = null
    try {
      starterGvl = await this.#readPresetScene('sunset')
    } catch { /* optional starter */ }
    let llmAvailable = false
    try {
      llmAvailable = typeof this.ctx.get('llm')?.stream === 'function'
    } catch { /* optional service */ }
    return {
      records: cloneJson(this.state.records),
      recovery: this.recoveryNotice,
      presets,
      starterGvl,
      defaults: { ...DEFAULTS },
      styles: RENDER_STYLES,
      styleChoice: RENDER_STYLE_IDS.includes(this.state.styleChoice) ? this.state.styleChoice : 'none',
      referenceExperience: { available: this.referencePack.entries.length > 0, max: 3, count: this.referencePack.entries.length },
      limits: { minSide: 64, maxSide: 1536, maxPromptChars: MAX_PROMPT_CHARS, maxLayers: 160 },
      planner: {
        contract: PLAN_STRUCTURE_VERSION,
        provider: this.provider,
        model: this.model,
        available: llmAvailable,
        timeoutMs: this.planTimeoutMs,
        maxTokens: this.maxTokens,
        reasoningEffort: this.reasoningEffort,
      },
      engine: {
        ready: this.pythonAvailable,
        python: this.python,
        probe: this.pythonProbe,
        workspace: this.workspace,
        dataDir: this.dataDir,
        renderTimeoutMs: this.renderTimeoutMs,
      },
    }
  }

  // ------------------------------------------------------------------ presets

  #presetDef(id) {
    const def = PRESET_DEFS.find((entry) => entry.id === id)
    if (def === undefined) throw new GenesisError(`Unknown preset ${JSON.stringify(id)}.`, 'NOT_FOUND')
    return def
  }

  #presetScenePath(def) {
    return path.join(this.workspace, 'project-genesis', 'experiments', 'phase4', def.dir, 'scene.gvl.json')
  }

  #presetImagePath(def) {
    const dir = path.join(this.workspace, 'project-genesis', 'experiments', 'phase4', def.dir)
    for (const name of ['out_final.png', 'out_rev1.png', 'out_initial.png']) {
      const candidate = path.join(dir, name)
      if (existsSync(candidate)) return candidate
    }
    return null
  }

  async #readPresetScene(id) {
    const def = this.#presetDef(id)
    try {
      const scene = JSON.parse(await fsp.readFile(this.#presetScenePath(def), 'utf8'))
      if (!isPlainObject(scene)) throw new Error('Expected a JSON object')
      return scene
    } catch (error) {
      throw new GenesisError(`Could not read preset ${id} (${error.message})`, 'PRESET_FAILED')
    }
  }

  async #presetList() {
    const list = []
    for (const def of PRESET_DEFS) {
      try {
        const scene = await this.#readPresetScene(def.id)
        const image = this.#presetImagePath(def)
        list.push({
          id: def.id,
          labelZh: def.labelZh,
          labelEn: def.labelEn,
          name: typeof scene.name === 'string' ? scene.name : def.id,
          description: typeof scene.description === 'string' ? scene.description : '',
          width: scene.canvas?.width ?? 0,
          height: scene.canvas?.height ?? 0,
          seed: scene.seed ?? 0,
          layerCount: Array.isArray(scene.layers) ? scene.layers.length : 0,
          thumbnail: image === null ? null : `${ROUTE_PATH}?asset=preset&id=${def.id}`,
          scenePath: path.relative(this.workspace, this.#presetScenePath(def)),
        })
      } catch { /* a missing scene is simply not offered */ }
    }
    return list
  }

  /** Persist ONLY an explicit user pick. No model/topic/record inference. */
  async setStyleChoice(style) {
    await this.ready()
    const chosen = normalizeRenderStyle(style)
    this.state.styleChoice = chosen
    await this.#save()
    return { styleChoice: chosen }
  }

  async loadPreset(id) {
    await this.ready()
    const def = this.#presetDef(String(id ?? ''))
    const gvl = await this.#readPresetScene(def.id)
    return {
      id: def.id,
      labelZh: def.labelZh,
      labelEn: def.labelEn,
      gvl,
    }
  }

  async readPresetImage(id) {
    await this.ready()
    const def = this.#presetDef(String(id ?? ''))
    const file = this.#presetImagePath(def)
    if (file === null) throw new GenesisError(`No image for preset ${id}.`, 'NOT_FOUND')
    return { data: await fsp.readFile(file), mediaType: 'image/png' }
  }

  /** Local real style thumbnail (rendered by our own engine; no external image). */
  async readStyleThumb(id) {
    await this.ready()
    const styleId = String(id ?? '')
    if (!RENDER_STYLE_IDS.includes(styleId)) throw new GenesisError(`Unknown style ${styleId}.`, 'NOT_FOUND')
    const file = path.join(this.workspace, 'dsh-genesis', 'docs', 'style_thumbs', `${styleId}.png`)
    try { return { data: await fsp.readFile(file), mediaType: 'image/png' } }
    catch { throw new GenesisError(`No thumbnail for style ${styleId}.`, 'NOT_FOUND') }
  }

  // ------------------------------------------------------------------ helpers

  #record(id) {
    const record = this.state.records.find((entry) => entry.id === id)
    if (record === undefined) throw new GenesisError(`Record ${JSON.stringify(id)} not found.`, 'NOT_FOUND')
    return record
  }

  #newId() {
    return `gen-${Date.now().toString(36)}-${crypto.randomBytes(3).toString('hex')}`
  }

  #listRecord(record) {
    if (!this.state.records.some((entry) => entry.id === record.id)) this.state.records.unshift(record)
  }

  #findExisting(id) {
    return this.state.records.find((entry) => entry.id === id)
  }

  #syncSettings(record) {
    const settings = settingsOfGvl(record.gvl)
    record.seed = settings.seed
    record.width = settings.width
    record.height = settings.height
    record.supersample = settings.supersample
  }

  async #enqueue(task) {
    const run = this._queue.then(task, task)
    this._queue = run.then(() => undefined, () => undefined)
    return run
  }

  async #withRenderLock(task) {
    if (this._busy) throw new GenesisError('Planning or rendering is already in progress. Try again shortly.', 'BUSY')
    this._busy = true
    try {
      return await this.#enqueue(async () => {
        try {
          return await task()
        } finally {
          this._busy = false
        }
      })
    } catch (error) {
      this._busy = false
      throw error
    }
  }

  async #fail(record, error, { stage, code }) {
    const message = error instanceof Error ? error.message : String(error)
    record.status = 'error'
    record.error = message
    record.errorStage = stage
    record.errorCode = code ?? error?.code ?? 'GENESIS_ERROR'
    record.updatedAt = nowIso()
    this.#listRecord(record)
    await this.#save()
    throw new GenesisError(message, code ?? error?.code ?? 'GENESIS_ERROR', { record: cloneJson(record) })
  }

  #archiveRecord(record) {
    // Before any history cleanup, keep a recoverable copy of both the scene
    // (full record incl. gvl/versions) and the PNG. If archiving fails we do
    // NOT delete anything.
    try {
      const dir = path.join(this.archiveDir, record.id)
      mkdirSync(dir, { recursive: true })
      writeFileSync(path.join(dir, 'record.json'), `${JSON.stringify(record, null, 2)}\n`, 'utf8')
      if (typeof record.image === 'string' && record.image.startsWith('images/') && !record.image.includes('..')) {
        const src = path.join(this.dataDir, record.image)
        if (existsSync(src)) copyFileSync(src, path.join(dir, 'out.png'))
      }
      return true
    } catch {
      return false
    }
  }

  #trimHistory() {
    // A failure/draft must never be the event that evicts a completed work.
    if (this.state.records[0]?.status !== 'done') return
    const evict = new Set(pickHistoryEvictions(this.state.records, MAX_HISTORY))
    if (evict.size === 0) return
    const remove = new Set()
    for (const record of this.state.records) {
      if (!evict.has(record.id)) continue
      if (!this.#archiveRecord(record)) continue
      remove.add(record.id)
      if (typeof record.image === 'string' && record.image.startsWith('images/') && !record.image.includes('..')) {
        void fsp.unlink(path.join(this.dataDir, record.image)).catch(() => {})
      }
    }
    this.state.records = this.state.records.filter((record) => !remove.has(record.id))
  }

  // ----------------------------------------------------------------- planner

  async #planWithLlm({ prompt, settings, signal, references = [], style = 'none', compositionDirectives = [] }) {
    let llm
    try {
      llm = this.ctx.get('llm')
    } catch { /* optional */ }
    if (llm === undefined || typeof llm.stream !== 'function') {
      throw new GenesisError('No host model (ctx.llm) available. Load a preset or enter GVL, then render it directly.', 'NO_LLM')
    }
    const timeout = AbortSignal.timeout(this.planTimeoutMs)
    const combined = signal === undefined ? timeout : AbortSignal.any([signal, timeout])
    const started = Date.now()
    let text = ''
    let blockText = ''
    let reasoningChars = 0
    const chunkCounts = {}
    let usage = null
    let finish
    const diagnostics = () => ({
      finishKind: finish?.kind ?? null, usage,
      textChars: (text.trim() || blockText.trim()).length,
      reasoningChars, chunkCounts: { ...chunkCounts },
    })
    const fail = (message, code) => {
      const error = new GenesisError(message, code)
      error.plannerDiagnostics = diagnostics()
      error.planText = text.trim() !== '' ? text.trim() : blockText.trim()
      throw error
    }
    try {
      for await (const chunk of llm.stream({
        provider: this.provider,
        model: this.model,
        reasoningEffort: this.reasoningEffort,
        system: PLAN_SYSTEM_PROMPT,
        messages: [{
          role: 'user',
          content: [{ type: 'text', text: buildPlanUserMessage({ prompt, ...settings, style, compositionDirectives }) + formatReferenceContext(references) }],
        }],
        maxTokens: this.maxTokens,
        temperature: 0.7,
        signal: combined,
      })) {
        const type = chunk?.type
        chunkCounts[type] = (chunkCounts[type] ?? 0) + 1
        if (type === 'text-delta') text += chunk.text ?? ''
        else if (type === 'reasoning-delta') reasoningChars += (chunk.text ?? '').length
        else if (type === 'block-end' && chunk.block?.type === 'text') blockText += chunk.block.text ?? ''
        else if (type === 'usage') usage = normalizeUsage(chunk.usage)
        else if (type === 'finish') finish = chunk.reason
      }
    } catch (error) {
      if (timeout.aborted === true) {
        fail(`Planning timed out after ${Math.round(this.planTimeoutMs / 1000)} seconds. Retry or simplify the description.`, 'PLAN_TIMEOUT')
      }
      if (signal?.aborted === true) fail('Planning cancelled.', 'ABORTED')
      fail(`Planning request failed (${error?.message ?? String(error)})`, 'PLAN_FAILED')
    }
    if (timeout.aborted === true) {
      fail(`Planning timed out after ${Math.round(this.planTimeoutMs / 1000)} seconds. Retry or simplify the description.`, 'PLAN_TIMEOUT')
    }
    if (signal?.aborted === true) fail('Planning cancelled.', 'ABORTED')
    if (finish === undefined) fail('The model did not return a finish status.', 'PLAN_FAILED')
    if (finish.kind === 'error') {
      fail(`Planning failed (${finish.failure?.message ?? 'model error'})`, 'PLAN_ERROR')
    }
    if (finish.kind === 'aborted') {
      fail(`Planning stopped (${finish.failure?.message ?? 'model request aborted'})`, 'PLAN_ABORTED')
    }
    if (finish.kind === 'tool-calls') fail('Rejected an unexpected tool call from the planner.', 'PLAN_FAILED')
    const output = text.trim() !== '' ? text.trim() : blockText.trim()
    if (output === '') {
      if (finish.kind === 'max-tokens') {
        fail(`The planner reached the ${this.maxTokens} token limit during reasoning (${reasoningChars} characters) without visible JSON. Usage recorded. No automatic retry. Shorten the prompt or reduce reasoning effort.`, 'PLAN_EMPTY')
      }
      if (reasoningChars > 0) {
        fail(`The planner returned reasoning only (${reasoningChars} characters), without visible GVL (finish=${finish.kind}). Usage recorded. No automatic retry.`, 'PLAN_EMPTY')
      }
      fail('The planner returned no text.', 'PLAN_EMPTY')
    }
    let gvl
    try {
      gvl = parseGvlText(output)
    } catch (error) {
      if (finish.kind === 'max-tokens') {
        fail('The token limit truncated the GVL JSON. Edit the preserved draft and render directly to avoid another planning charge.', 'PLAN_TRUNCATED')
      }
      fail(error.message, error.code ?? 'PLAN_BAD_JSON')
    }
    return {
      gvl,
      text: output,
      usage,
      seconds: secondsSince(started),
      finishKind: finish.kind,
      reasoningChars,
      chunkCounts: { ...chunkCounts },
    }
  }

  // --------------------------------------------------------------------- plan

  async plan(payload) {
    await this.ready()
    const rawPrompt = normalizePrompt(payload?.prompt)
    const parsedComposition = parseCompositionDirectives(rawPrompt)
    const prompt = parsedComposition.prompt
    const compositionDirectives = parsedComposition.directives
    const settings = normalizeSettings({
      seed: payload?.seed,
      width: payload?.width,
      height: payload?.height,
      supersample: payload?.supersample,
    })
    const styleOverride = payload?.style === undefined ? undefined : normalizeRenderStyle(payload.style)
    const effectiveStyle = styleOverride ?? (RENDER_STYLE_IDS.includes(this.state.styleChoice) ? this.state.styleChoice : 'none')
    const fitOverride = payload?.fit === true ? true : payload?.fit === false ? false : undefined
    const useExperience = payload?.useExperience !== false
    const existingId = typeof payload?.recordId === 'string' && payload.recordId !== '' ? payload.recordId : null
    const signal = payload?.signal
    if (existingId !== null) this.#record(existingId)
    const priorMode = existingId !== null ? this.#record(existingId).creationMode : undefined
    const creationMode = normalizeCreationMode(payload?.creationMode, priorMode ?? 'paint2d')

    // Landscape content route is now style-neutral: the user's chosen style
    // (including default none) is passed through unchanged; never silently ink.
    if (payload?.forceGeneric !== true && compositionDirectives.length === 0 && isLandscapePrompt(prompt)) {
      const landscapeStyle = effectiveStyle
      const chosen = buildLandscapeGvl({
        prompt, width: settings.width, height: settings.height,
        seed: settings.seed, style: landscapeStyle, creationMode,
      })
      const rec = await this.render({
        gvl: chosen, prompt, ...settings, supersample: 1, style: landscapeStyle,
        fit: false, useExperience, creationMode, ...(existingId !== null ? { recordId: existingId } : {}),
      })
      const stored = this.#record(rec.id)
      stored.source = 'prompt'
      stored.useExperience = false
      stored.references = []
      await this.#save()
      return cloneJson(stored)
    }

    let llmAvailable = false
    try {
      llmAvailable = typeof this.ctx.get('llm')?.stream === 'function'
    } catch { /* optional service */ }
    if (!llmAvailable) {
      throw new GenesisError('No host model (ctx.llm) available. Load a preset or enter GVL, then render it directly.', 'NO_LLM')
    }
    // Cost confirmation for prompts that USED to take the free local route but
    // are not pure under the new content scope. Never auto-fallback to old
    // eligibility (that swallowed subjects); never call the LLM before the
    // caller explicitly confirms. Cancelling is zero-call.
    if (payload?.forceGeneric !== true && compositionDirectives.length === 0
        && payload?.confirmLegacyPaid !== true && wasLegacyFreeLandscape(prompt)) {
      throw new GenesisError('This prompt previously used the free local landscape renderer. The updated path uses paid DeepSeek planning. Confirm explicitly (confirmLegacyPaid: true) to proceed. Cancelling makes no model call.', 'LEGACY_PAID_CONFIRM_REQUIRED')
    }

    return this.#withRenderLock(async () => {
      const now = nowIso()
      let record
      if (existingId !== null) {
        record = this.#record(existingId)
        record.prompt = rawPrompt
        record.compositionDirectives = compositionDirectives
        record.seed = settings.seed
        record.width = settings.width
        record.height = settings.height
        record.supersample = settings.supersample
        record.source = 'retry'
        record.updatedAt = now
      } else {
        record = {
          id: this.#newId(),
          prompt: rawPrompt,
          compositionDirectives,
          gvl: null,
          seed: settings.seed,
          width: settings.width,
          height: settings.height,
          supersample: settings.supersample,
          planningText: null,
          createdAt: now,
          updatedAt: now,
          seconds: 0,
          rating: 0,
          favorite: false,
          status: 'error',
          error: null,
          errorStage: null,
          errorCode: null,
          source: 'prompt',
          presetId: null,
          image: null,
          imageBytes: null,
          imageRev: 0,
          planner: null,
          references: [],
          referenceReport: null,
          useExperience: true,
          style: effectiveStyle,
          versions: [],
        }
      }
      this.#listRecord(record)
      record.useExperience = useExperience
      record.style = effectiveStyle
      if (useExperience) {
        const refDetail = describeReferenceSelection(this.referencePack, prompt, effectiveStyle, 3)
        record.references = refDetail.references
        record.referenceReport = { enabled: true, hits: refDetail.hits, gaps: refDetail.gaps }
      } else {
        record.references = []
        record.referenceReport = { enabled: false, hits: [], gaps: [] }
      }

      let planned
      const planStart = Date.now()
      try {
        planned = await this.#planWithLlm({ prompt, settings, signal, references: record.references, style: effectiveStyle, compositionDirectives })
      } catch (error) {
        const diag = error?.plannerDiagnostics ?? {}
        record.planner = {
          provider: this.provider, model: this.model, seconds: secondsSince(planStart),
          reasoningEffort: this.reasoningEffort,
          ...(diag.finishKind ? { finishKind: diag.finishKind } : {}),
          ...(diag.usage ? { usage: diag.usage } : {}),
          ...(typeof diag.reasoningChars === 'number' ? { reasoningChars: diag.reasoningChars } : {}),
          ...(typeof diag.textChars === 'number' ? { textChars: diag.textChars } : {}),
          ...(diag.chunkCounts ? { chunkCounts: diag.chunkCounts } : {}),
        }
        record.planner.protocol = PLANNER_PROTOCOL_VERSION
        if (typeof error?.planText === 'string' && error.planText.length > 0) {
          record.planningText = error.planText.slice(0, MAX_PLAN_CHARS)
        }
        return this.#fail(record, error, { stage: 'plan', code: error?.code ?? 'PLAN_FAILED' })
      }

      record.planner = {
        provider: this.provider,
        model: this.model,
        seconds: planned.seconds,
        finishKind: planned.finishKind,
        reasoningEffort: this.reasoningEffort,
        ...(planned.usage ? { usage: planned.usage } : {}),
        ...(planned.reasoningChars ? { reasoningChars: planned.reasoningChars } : {}),
        ...(planned.chunkCounts ? { chunkCounts: planned.chunkCounts } : {}),
      }

      record.planner.protocol = PLANNER_PROTOCOL_VERSION
      let gvl
      let plannedInput = planned.gvl
      if (isPlainObject(planned.gvl)) {
        // Keep the raw candidate so a structural/expression failure remains
        // editable in the UI without paying for another planning call.
        record.gvl = cloneJson(planned.gvl)
        try {
          const repaired = repairPlannedContainers(planned.gvl)
          if (repaired.repairs.length > 0) {
            record.preRepairGvl = cloneJson(planned.gvl)
            record.containerRepairs = repaired.repairs
            plannedInput = repaired.spec
          }
        } catch (error) {
          return this.#fail(record, error, { stage: 'validate', code: error?.code ?? 'BAD_GVL' })
        }
      }
      if (typeof planned.text === 'string') record.planningText = planned.text
      const blendFixes = normalizeModelBlendAliases(plannedInput)
      if (blendFixes.length > 0) record.modelBlendAliases = blendFixes
      try {
        gvl = normalizeGvl(plannedInput, {
          ...settings,
          style: effectiveStyle,
          ...(fitOverride !== undefined ? { fit: fitOverride } : {}),
        })
        if (compositionDirectives.length > 0) {
          const outcome = applyCompositionDirectives(gvl, compositionDirectives)
          record.composition = { applied: outcome.applied, targets: outcome.targets, directives: compositionDirectives }
        }
      } catch (error) {
        return this.#fail(record, error, { stage: 'validate', code: error?.code ?? 'BAD_GVL' })
      }
      // R14: creation mode is explicit. New plans default to pure-2D painting;
      // this replaces the earlier auto-Blender default. Historical GVLs without
      // creationMode are never rewritten by this path.
      record.creationMode = creationMode
      const modeFigures = applyCreationModeToSpec(gvl, creationMode)
      record.blenderPolicy = { installed: existsSync(process.env.GENESIS_BLENDER_BIN || '/Applications/Blender.app/Contents/MacOS/Blender'), mode: creationMode, figures: modeFigures }

      // New plans always use GVL 1.1 semantics; old saved 1.0 GVLs remain
      // exactly reproducible through the engine's legacy branch.
      if (gvl.gvl === '1.0') gvl.gvl = GVL_VERSION
      const guard = normalizeSceneSpec(gvl, { prompt, width: settings.width, height: settings.height })
      record.sceneGuard = guard
      record.scenePlan = compileScenePlan(gvl)
      // Fresh 1.1 scifi plans always get the local material fallback; old 1.0
      // drawings are never retrofitted. Protected natural surfaces opt out;
      // an explicit low colour-count request also opts out.
      if (gvl.gvl === '1.1' && gvl.render_style === 'scifi' && gvl.explicitColorLimit === undefined) gvl.styleKit = 'scifi'
      record.gvl = gvl
      record.style = gvl.render_style ?? 'none'
      record.versions.push({ at: nowIso(), reason: 'plan', gvl: cloneJson(gvl) })
      const suggestions = postFixSuggestions(gvl)
      if (suggestions.length > 0) {
        const fixed = applyPostFixSuggestions(gvl, suggestions)
        if (fixed.changed > 0) {
          gvl = fixed.spec
          record.gvl = gvl
          record.style = gvl.render_style ?? record.style
          record.suggestions = { applied: true, items: suggestions, label: 'Contrast out of range. Restore the previous version to undo.' }
          record.versions.push({ at: nowIso(), reason: 'suggestion', gvl: cloneJson(gvl) })
        }
      }
      // Fresh LLM plans opt into the reusable learned craft pass. This is
      // the generic path only; hand-authored/legacy GVL and landscape direct
      // are left exactly as authored.
      gvl.learnedCraft = true
      if (payload?.experimentalLearnedTone === true) gvl.learnedTone = true
      else delete gvl.learnedTone
        // An explicit request for negative space should guide composition.
      // turns on a quiet margin before drawing (not a pixel filter).
      const quietMargin = quietMarginForPrompt(prompt)
      if (quietMargin > 0) gvl.composition = { ...(isPlainObject(gvl.composition) ? gvl.composition : {}), quietMargin }
      record.gvl = gvl
      this.#syncSettings(record)
      record.style = gvl.render_style ?? record.style ?? 'none'
      record.prompt = prompt
      record.updatedAt = nowIso()

      // Round-7: one local tiny-preview comparison after this single plan.
      // No extra LLM call; hard visibility/bounds checks come before the small
      // learned ranker; low confidence leaves the original plan unchanged.
      try {
        const pick = await this.#previewSelect(gvl, signal, prompt)
        record.qualitySelection = { selected: pick.selected, reason: pick.reason, margin: pick.margin,
          candidateScores: pick.candidateScores, violations: pick.violations, applied: pick.changed === true }
        if (pick.connectionRepairs !== undefined) record.connectionRepairs = pick.connectionRepairs
        if (pick.figureReports !== undefined) record.figureReports = pick.figureReports
        if (pick.edgeEnvironmentRepairs !== undefined) record.edgeEnvironmentRepairs = pick.edgeEnvironmentRepairs
        if (pick.maskRepairs !== undefined) record.maskRepairs = pick.maskRepairs
        if (pick.changed === true && pick.selectedSpec !== undefined) {
          const originalBefore = cloneJson(gvl)
          gvl = pick.selectedSpec
          gvl.round7Preview = { selected: pick.selected, reason: pick.reason }
          record.gvl = gvl
          record.style = gvl.render_style ?? record.style
          record.versions.push({ at: nowIso(), reason: 'preview-select', gvl: cloneJson(gvl) })
          record.versions[record.versions.length - 2] = { ...record.versions[record.versions.length - 2], gvl: originalBefore }
        }
      } catch (error) {
        if (error?.code === 'ABORTED') throw error
        record.qualitySelection = { selected: 'original', reason: 'selector-unavailable', applied: false,
          error: String(error?.message ?? error).slice(0, 300) }
      }
      // Truthful structure verification (no model call): requires figure layers
      // for described people, and part-specific connections for specified body
      // contact; then checks the local preview's measured repair statuses.
      try {
        const pick = record.qualitySelection ?? {}
        const checked = pick.reason !== 'selector-unavailable' && pick.reason !== 'selector-error'
        record.structureCheck = evaluateHumanPlanContract(gvl, prompt, {
          checked,
          connectionRepairs: record.connectionRepairs ?? null,
          figureReports: record.figureReports ?? null,
        })
      } catch (error) {
        record.structureCheck = { version: PLAN_STRUCTURE_VERSION, required: true, structuralMet: false, actualChecked: false,
          satisfied: false, issues: ['contract-check-error'], issueMessages: [String(error?.message ?? error).slice(0, 240)] }
      }
      if (has3dFigureSpec(gvl) && record.structureCheck?.requirements?.requiresPartContact) mark3dContactUnverified(record.structureCheck)
      if (record.sceneGuard) record.sceneGuard.structure = record.structureCheck
      record.planner.structureContract = PLAN_STRUCTURE_VERSION

      // Stage 1 may stop here: the UI can show "planning finished" and let
      // the user render (or cancel) separately. No render cost was paid yet.
      if (payload?.skipRender === true) {
        record.status = 'draft'
        record.error = null
        record.errorStage = null
        record.errorCode = null
        record.updatedAt = nowIso()
        await this.#save()
        return cloneJson(record)
      }

      try {
        await this.#renderRecord(record, signal)
      } catch (error) {
        return this.#fail(record, error, { stage: error?.stage ?? 'render', code: error?.code ?? 'RENDER_FAILED' })
      }
      await this.#refreshStructureCheck(record, signal)
      record.updatedAt = nowIso()
      if (existingId === null) this.#trimHistory()
      await this.#save()
      return cloneJson(record)
    })
  }

  // ------------------------------------------------------------------- render

  async render(payload) {
    await this.ready()
    if (payload?.gvl === undefined || payload?.gvl === null) {
      throw new GenesisError('Missing GVL. Paste JSON in the editor.', 'BAD_REQUEST')
    }
    const savedStyle = RENDER_STYLE_IDS.includes(this.state.styleChoice) ? this.state.styleChoice : 'none'
    const renderStyle = payload?.style === undefined ? savedStyle : normalizeRenderStyle(payload.style)
    // Keep legacy manual GVLs byte-shape-compatible when they have no style
    // field and the saved pick is plain none. If they carry any style, the
    // user's effective pick still overrides it (never history/model inference).
    const hasGvlStyle = payload.gvl !== null && typeof payload.gvl === 'object' && typeof payload.gvl.render_style === 'string'
    const styleOption = payload.style !== undefined || hasGvlStyle || savedStyle !== 'none'
    let spec
    try {
      spec = normalizeGvl(payload.gvl, {
        seed: payload.seed,
        width: payload.width,
        height: payload.height,
        supersample: payload.supersample,
        ...(styleOption ? { style: renderStyle } : {}),
        ...(payload.fit === true ? { fit: true } : payload.fit === false ? { fit: false } : {}),
      })
    } catch (error) {
      throw new GenesisError(error.message, error.code ?? 'BAD_GVL')
    }
    const existingId = typeof payload?.recordId === 'string' && payload.recordId !== '' ? payload.recordId : null
    if (existingId !== null) this.#record(existingId)
    // An explicit payload mode is a user switch/re-render. Else use a saved mode
    // (new records); legacy/manual GVL without one stays byte-semantics intact.
    let creationMode = null
    if (payload?.creationMode !== undefined && payload?.creationMode !== null && payload?.creationMode !== '') creationMode = normalizeCreationMode(payload.creationMode)
    else if (typeof spec.creationMode === 'string' && CREATION_MODE_IDS.includes(spec.creationMode)) creationMode = spec.creationMode
    else if (existingId !== null && CREATION_MODE_IDS.includes(this.#record(existingId).creationMode)) creationMode = this.#record(existingId).creationMode
    if (creationMode !== null) applyCreationModeToSpec(spec, creationMode)
    const promptText = typeof payload?.prompt === 'string' ? payload.prompt.trim().slice(0, MAX_PROMPT_CHARS) : null
    const presetId = typeof payload?.presetId === 'string' && PRESET_DEFS.some((d) => d.id === payload.presetId)
      ? payload.presetId : null
    const signal = payload?.signal

    return this.#withRenderLock(async () => {
      const now = nowIso()
      let record
      if (existingId !== null) {
        record = this.#record(existingId)
        const changed = record.gvl === null || stableStringify(record.gvl) !== stableStringify(spec)
        record.gvl = spec
        if (changed) record.versions.push({ at: now, reason: 'edit', gvl: cloneJson(spec) })
        if (promptText !== null && promptText !== '') record.prompt = promptText
        if (presetId !== null) record.presetId = presetId
        record.updatedAt = now
      } else {
        const prompt = promptText !== null && promptText !== '' ? promptText : gvlLabel(spec)
        record = {
          id: this.#newId(),
          prompt,
          gvl: spec,
          seed: spec.seed,
          width: spec.canvas.width,
          height: spec.canvas.height,
          supersample: spec.canvas.supersample,
          createdAt: now,
          updatedAt: now,
          seconds: 0,
          rating: 0,
          favorite: false,
          status: 'error',
          error: null,
          errorStage: null,
          errorCode: null,
          source: presetId !== null ? 'preset' : 'manual',
          presetId,
          image: null,
          imageBytes: null,
          imageRev: 0,
          planner: null,
          versions: [{ at: now, reason: presetId !== null ? 'preset' : 'initial', gvl: cloneJson(spec) }],
        }
        this.#listRecord(record)
      }
      if (creationMode !== null) record.creationMode = creationMode
      this.#syncSettings(record)
      record.style = spec.render_style ?? record.style ?? 'none'
      if (existingId !== null) await this.#recheckPromptDraft(record, 'render', signal)
      try {
        await this.#renderRecord(record, signal)
      } catch (error) {
        return this.#fail(record, error, { stage: error?.stage ?? 'render', code: error?.code ?? 'RENDER_FAILED' })
      }
      await this.#refreshStructureCheck(record, signal)
      record.updatedAt = nowIso()
      if (existingId === null) this.#trimHistory()
      await this.#save()
      return cloneJson(record)
    })
  }

  async retry(id) {
    await this.ready()
    const record = this.#record(String(id ?? ''))
    if (record.gvl === null) {
      return this.plan({
        recordId: record.id,
        prompt: record.prompt,
        seed: record.seed,
        width: record.width,
        height: record.height,
        supersample: record.supersample,
        useExperience: record.useExperience !== false,
        style: RENDER_STYLE_IDS.includes(this.state.styleChoice) ? this.state.styleChoice : 'none',
      })
    }
    return this.#withRenderLock(async () => {
      // Same-GVL local retry uses the same one local preview/repair as render;
      // manual/preset records and rollback are deliberately excluded.
      await this.#recheckPromptDraft(record, 'retry')
      try {
        await this.#renderRecord(record)
      } catch (error) {
        return this.#fail(record, error, { stage: error?.stage ?? 'render', code: error?.code ?? 'RENDER_FAILED' })
      }
      await this.#refreshStructureCheck(record)
      record.updatedAt = nowIso()
      await this.#save()
      return cloneJson(record)
    })
  }

  async rollback(id, versionIndex) {
    await this.ready()
    const record = this.#record(String(id ?? ''))
    const index = Number(versionIndex)
    if (!Number.isInteger(index) || index < 0 || index >= record.versions.length) {
      throw new GenesisError('The selected version does not exist.', 'BAD_REQUEST')
    }
    return this.#withRenderLock(async () => {
      const target = record.versions[index]
      if (index !== record.versions.length - 1) {
        record.versions.push({
          at: nowIso(),
          reason: 'rollback',
          rollbackTo: index + 1,
          gvl: cloneJson(target.gvl),
        })
      }
      record.gvl = cloneJson(target.gvl)
      this.#syncSettings(record)
      try {
        await this.#renderRecord(record)
      } catch (error) {
        return this.#fail(record, error, { stage: error?.stage ?? 'render', code: error?.code ?? 'RENDER_FAILED' })
      }
      await this.#refreshStructureCheck(record)
      record.updatedAt = nowIso()
      await this.#save()
      return cloneJson(record)
    })
  }

  async rate(id, rating) {
    await this.ready()
    const value = Number(rating)
    if (!Number.isFinite(value) || value < 0 || value > 100) {
      throw new GenesisError('Enter a rating from 0 to 100.', 'BAD_REQUEST')
    }
    return this.#enqueue(async () => {
      const record = this.#record(String(id ?? ''))
      record.rating = Math.round(value)
      record.updatedAt = nowIso()
      await this.#save()
      return cloneJson(record)
    })
  }

  async favorite(id, favorite) {
    await this.ready()
    return this.#enqueue(async () => {
      const record = this.#record(String(id ?? ''))
      record.favorite = favorite === true
      record.updatedAt = nowIso()
      await this.#save()
      return cloneJson(record)
    })
  }

  async delete(id) {
    await this.ready()
    return this.#enqueue(async () => {
      const value = String(id ?? '')
      const index = this.state.records.findIndex((entry) => entry.id === value)
      if (index === -1) throw new GenesisError(`Record ${JSON.stringify(value)} not found.`, 'NOT_FOUND')
      const [record] = this.state.records.splice(index, 1)
      if (typeof record.image === 'string' && !record.image.includes('..') && path.isAbsolute(record.image) === false) {
        await fsp.unlink(path.join(this.dataDir, record.image)).catch(() => {})
      }
      await this.#save()
      return { id: record.id }
    })
  }

  // ------------------------------------------------------------------ renderer

  async #renderRecord(record, signal) {
    const started = Date.now()
    const spec = record.gvl
    const outputName = `${record.id}-${Date.now().toString(36)}-${crypto.randomBytes(2).toString('hex')}.png`
    const tmpOutput = path.join(this.tmpDir, outputName)
    try {
      // Preflight compiles every expression and validates structure at a tiny
      // probe size before paying for a full render. Errors keep a layer id.
      // (Recorded as the render stage to preserve the round-1 error contract.)
      await this.#validateSpec(spec, signal)
      const result = await this.#runEngine(spec, tmpOutput, signal)
      let figureBackends = null
      for (const line of String(result.stdout ?? '').split(/\r?\n/)) {
        if (!line.startsWith('GENESIS_FIGURE_BACKENDS ')) continue
        try { const parsed = JSON.parse(line.slice('GENESIS_FIGURE_BACKENDS '.length)); if (Array.isArray(parsed)) figureBackends = parsed } catch {}
      }
      record.figureBackends = figureBackends
      record.creationModeReport = creationModeReport(spec, record.creationMode || spec.creationMode, figureBackends)
      const finalPath = path.join(this.imagesDir, `${record.id}.png`)
      await fsp.rename(tmpOutput, finalPath)
      record.image = `images/${record.id}.png`
      record.imageBytes = result.bytes
      record.imageRev = (Number.isInteger(record.imageRev) ? record.imageRev : 0) + 1
      record.seconds = result.seconds
      record.durationMs = result.ms
      record.engine = { seconds: result.seconds, stdout: trimOutput(result.stdout, 300), figureBackends }
      record.status = 'done'
      record.error = null
      record.errorStage = null
      record.errorCode = null
      record.updatedAt = nowIso()
      this.#syncSettings(record)
    } catch (error) {
      record.status = 'error'
      record.error = error instanceof Error ? error.message : String(error)
      record.errorCode = error?.code ?? 'RENDER_FAILED'
      record.seconds = secondsSince(started)
      record.updatedAt = nowIso()
      await fsp.unlink(tmpOutput).catch(() => {})
      throw error
    }
  }

  async #validateSpec(spec, signal) {
    const specPath = path.join(this.tmpDir, `validate-${Date.now().toString(36)}-${crypto.randomBytes(4).toString('hex')}.json`)
    await fsp.writeFile(specPath, JSON.stringify(spec), 'utf8')
    try {
      await this.#spawnPython(['-m', 'genesis_engine', '--validate', specPath], signal)
    } catch (error) {
      let message = error instanceof Error ? error.message : String(error)
      if (message.startsWith('GVL render failed: ')) {
        message = `GVL render failed during preflight: ${message.slice('GVL render failed: '.length)}`
      }
      throw new GenesisError(message, error?.code === 'ABORTED' ? 'ABORTED' : 'RENDER_FAILED')
    } finally {
      await fsp.unlink(specPath).catch(() => {})
    }
  }

  async #runEngine(spec, outPath, signal) {
    const specPath = path.join(this.tmpDir, `spec-${Date.now().toString(36)}-${crypto.randomBytes(4).toString('hex')}.json`)
    await fsp.writeFile(specPath, JSON.stringify(spec), 'utf8')
    const started = Date.now()
    try {
      const run = await this.#spawnPython(['-m', 'genesis_engine', specPath, outPath], signal)
      let buffer
      try {
        buffer = await fsp.readFile(outPath)
      } catch (error) {
        throw new GenesisError(`The renderer produced no image (${error.message})`, 'RENDER_NO_OUTPUT')
      }
      if (buffer.length < 24 || buffer[0] !== 0x89) throw new GenesisError('Renderer output is not a PNG.', 'RENDER_BAD_OUTPUT')
      const dims = pngDimensions(buffer)
      const expected = gvlOutputSize(spec)
      if (dims.width !== expected.width || dims.height !== expected.height) {
        throw new GenesisError(`Output size ${dims.width}x${dims.height} differs from the requested ${expected.width}x${expected.height}.`, 'RENDER_BAD_OUTPUT')
      }
      return {
        seconds: secondsSince(started),
        ms: Date.now() - started,
        bytes: buffer.length,
        width: dims.width,
        height: dims.height,
        stdout: run.stdout,
      }
    } finally {
      await fsp.unlink(specPath).catch(() => {})
    }
  }

  #applyAutomatic3dPolicy(record) {
    if (!(record.source === 'prompt' || record.source === 'retry')) return 0
    // R14 creationMode governs new work; never auto-upgrade it to Blender.
    if (typeof record.creationMode === 'string' && record.creationMode !== '') return 0
    if (!record.gvl || promptExplicitlyFlat(record.prompt)) return 0
    const before = cloneJson(record.gvl); let n = 0, overrode = 0
    const mutate = (ls) => { for (const l of Array.isArray(ls) ? ls : []) {
      if (!l || typeof l !== 'object') continue
      if (l.type === 'figure' && !String(l.renderer ?? '').toLowerCase().startsWith('blender')) {
        if (l.renderer !== undefined) overrode++
        l.renderer = 'blender'; n++
      }
      if (l.type === 'group') mutate(l.layers)
    } }
    mutate(record.gvl.layers)
    if (n > 0) {
      // keep the actual pre-policy drawing as an immutable previous version
      record.versions.push({ at: nowIso(), reason: 'renderer-policy', gvl: cloneJson(record.gvl) })
      record.versions[record.versions.length - 2] = { ...record.versions[record.versions.length - 2], gvl: before }
      record.blenderPolicy = { ...(record.blenderPolicy ?? {}), installed: true, historicalUpgrade: true, defaulted: n, overrodePlannerLocal: overrode }
      record.blenderFigures = n
      record.updatedAt = nowIso()
    }
    return n
  }

  async #recheckPromptDraft(record, trigger, signal) {
    if (!(record.source === 'prompt' || record.source === 'retry')) return null
    this.#applyAutomatic3dPolicy(record)
    try {
      const pick = await this.#previewSelect(record.gvl, signal, record.prompt)
      // Redundant re-preview of already-repaired GVL reports already-connected:
      // preserve original applied diagnostics; refresh only when GVL changes.
      if (pick.changed === true) {
        record.qualitySelection = { selected: pick.selected, reason: pick.reason, margin: pick.margin,
          candidateScores: pick.candidateScores, violations: pick.violations, applied: true }
        if (pick.connectionRepairs !== undefined) record.connectionRepairs = pick.connectionRepairs
        if (pick.figureReports !== undefined) record.figureReports = pick.figureReports
        if (pick.edgeEnvironmentRepairs !== undefined) record.edgeEnvironmentRepairs = pick.edgeEnvironmentRepairs
        if (pick.maskRepairs !== undefined) record.maskRepairs = pick.maskRepairs
        if (pick.selectedSpec !== undefined) {
          const before = cloneJson(record.gvl)
          record.gvl = pick.selectedSpec
          record.gvl.round7Preview = { selected: pick.selected, reason: pick.reason }
          record.style = record.gvl.render_style ?? record.style
          record.versions.push({ at: nowIso(), reason: 'preview-select', gvl: cloneJson(record.gvl) })
          record.versions[record.versions.length - 2] = { ...record.versions[record.versions.length - 2], gvl: before }
        }
      }
      record.previewRecheck = { at: nowIso(), selected: pick.selected, reason: pick.reason,
        applied: pick.changed === true, trigger }
      return pick
    } catch (error) {
      if (error?.code === 'ABORTED') throw error
      record.previewRecheck = { at: nowIso(), selected: 'original', reason: 'selector-unavailable', applied: false,
        trigger, error: String(error?.message ?? error).slice(0, 300) }
      return null
    }
  }

  async #refreshStructureCheck(record, signal) {
    // After a successful local re-render, always recompute from the actual
    // final GVL: fresh render figure stats + read-only part-mask gap checks.
    // Never reuse preview-era structureCheck; never move coordinates/model.
    const prompt = String(record.prompt ?? '')
    const specPath = path.join(this.tmpDir, `structure-${Date.now().toString(36)}-${crypto.randomBytes(3).toString('hex')}.json`)
    const outPath = path.join(this.tmpDir, `structure-out-${Date.now().toString(36)}-${crypto.randomBytes(3).toString('hex')}.json`)
    try {
      await fsp.writeFile(specPath, JSON.stringify(record.gvl), 'utf8')
      await this.#spawnPython(['-m', 'genesis_engine.structure_check', specPath, outPath], signal)
      const raw = JSON.parse(await fsp.readFile(outPath, 'utf8'))
      record.structureCheck = evaluateHumanPlanContract(record.gvl, prompt, {
        checked: true, figureReports: raw.figures ?? [], actualConnections: raw.connections ?? [],
        holdOverlays: raw.hold_overlays ?? [],
      })
      record.structureCheck.readOnlyMeasured = true
      if (raw.finalPeople) {
        // R16.2 followup: same full-render ablation visibility as scene_audit.
        record.structureCheck.finalPeople = raw.finalPeople
        const req = record.structureCheck.requirements ?? {}
        const minVisible = Number(req.minFigures ?? 0)
        if (req.requiresFigure && Number(raw.finalPeople.visibleCount ?? 0) < minVisible) {
          record.structureCheck.satisfied = false
          const code = 'visible-figure-count-below-' + minVisible
          if (!Array.isArray(record.structureCheck.issues)) record.structureCheck.issues = []
          if (!record.structureCheck.issues.includes(code)) record.structureCheck.issues.push(code)
          if (!Array.isArray(record.structureCheck.issueMessages)) record.structureCheck.issueMessages = []
          const msg = 'Too few people visible in the final image (required ' + minVisible + ', visible ' + Number(raw.finalPeople.visibleCount ?? 0) + '). Figure count alone cannot verify visibility.'
          if (!record.structureCheck.issueMessages.includes(msg)) record.structureCheck.issueMessages.push(msg)
          if (record.qualitySelection && Array.isArray(record.qualitySelection.violations) && !record.qualitySelection.violations.includes(code)) record.qualitySelection.violations.push(code)
        }
      }
      if (Array.isArray(record.figureBackends) && record.figureBackends.some((b) => b?.actual === 'blender3d')) mark3dContactUnverified(record.structureCheck)
    } catch (error) {
      if (error?.code === 'ABORTED') throw error
      const base = evaluateHumanPlanContract(record.gvl, prompt, { checked: false })
      base.satisfied = false; base.actualChecked = false
      base.issues = [...new Set([...(base.issues ?? []), 'actual-check-unavailable'])]
      base.issueMessages = [...(base.issueMessages ?? []), 'Post-render checks unavailable: ' + String(error?.message ?? error).slice(0, 160)]
      record.structureCheck = base
    } finally {
      await fsp.unlink(specPath).catch(() => {})
      await fsp.unlink(outPath).catch(() => {})
    }
    if (record.sceneGuard) record.sceneGuard.structure = record.structureCheck
  }

  async #previewSelect(gvl, signal, prompt = '') {
    const specPath = path.join(this.tmpDir, `r7-spec-${Date.now().toString(36)}-${crypto.randomBytes(3).toString('hex')}.json`)
    const outPath = path.join(this.tmpDir, `r7-pick-${Date.now().toString(36)}-${crypto.randomBytes(3).toString('hex')}.json`)
    const modelPath = path.join(this.workspace, 'project-genesis', 'data', 'round7_quality_model.json')
    try {
      await fsp.writeFile(specPath, JSON.stringify(gvl), 'utf8')
      const args = ['-m', 'genesis_engine.preview_select', specPath, outPath, modelPath]
      // Never generic-delete an ellipse when the user language explicitly asks
      // for shadows/tree shade; no object-name matching is used.
      if (new RegExp(zh.scene.shadow, 'i').test(String(prompt ?? ''))) args.push('protect-shadow')
      await this.#spawnPython(args, signal)
      const raw = JSON.parse(await fsp.readFile(outPath, 'utf8'))
      if (raw.ok !== true) return { changed: false, selected: 'original', reason: 'selector-error', selectedSpec: gvl }
      return { changed: raw.changed === true, selected: raw.selected, reason: raw.reason, margin: raw.margin,
        candidateScores: raw.candidate_scores ?? {}, violations: raw.violations ?? [], selectedSpec: raw.selected_spec,
        connectionRepairs: raw.connectionRepairs ?? null, figureReports: raw.figureReports ?? null,
        edgeEnvironmentRepairs: raw.edgeEnvironmentRepairs ?? null, maskRepairs: raw.maskRepairs ?? null }
    } finally {
      await fsp.unlink(specPath).catch(() => {})
      await fsp.unlink(outPath).catch(() => {})
    }
  }

  #spawnPython(args, signal) {
    return new Promise((resolve, reject) => {
      let child
      try {
        child = spawn(this.python, args, {
          cwd: this.workspace,
          env: { ...process.env, PYTHONPATH: this.pythonPathEnv },
          stdio: ['ignore', 'pipe', 'pipe'],
        })
      } catch (error) {
        reject(new GenesisError(`Cannot start the Python renderer (${this.python}): ${error.message}`, 'ENGINE_SPAWN'))
        return
      }
      let stdout = ''
      let stderr = ''
      let settled = false
      let timedOut = false
      let timer
      const cleanup = () => {
        clearTimeout(timer)
        if (signal !== undefined) signal.removeEventListener('abort', onAbort)
      }
      const finish = (fn, value) => {
        if (settled) return
        settled = true
        cleanup()
        fn(value)
      }
      const onAbort = () => { try { child.kill('SIGKILL') } catch { /* already gone */ } }
      timer = setTimeout(() => {
        timedOut = true
        try { child.kill('SIGKILL') } catch { /* already gone */ }
      }, this.renderTimeoutMs)
      if (signal !== undefined) {
        if (signal.aborted) onAbort()
        else signal.addEventListener('abort', onAbort, { once: true })
      }
      child.stdout?.on('data', (data) => { stdout = (stdout + data.toString()).slice(-32000) })
      child.stderr?.on('data', (data) => { stderr = (stderr + data.toString()).slice(-32000) })
      child.on('error', (error) => {
        finish(reject, new GenesisError(`Cannot start the Python renderer (${this.python}): ${error.message}`, 'ENGINE_SPAWN'))
      })
      child.on('close', (code) => {
        if (timedOut) {
          finish(reject, new GenesisError(`Rendering timed out after ${Math.round(this.renderTimeoutMs / 1000)} seconds. Process stopped.`, 'RENDER_TIMEOUT'))
          return
        }
        if (signal?.aborted === true) {
          finish(reject, new GenesisError('Rendering cancelled.', 'ABORTED'))
          return
        }
        if (code !== 0) {
          const detail = trimOutput(stderr || stdout || `Exit code ${code}`, 700)
          finish(reject, new GenesisError(`GVL render failed: ${detail}`, 'RENDER_FAILED'))
          return
        }
        finish(resolve, { stdout, stderr })
      })
    })
  }

  // ------------------------------------------------------------------ assets

  async readRecordImage(id) {
    await this.ready()
    const record = this.#record(String(id ?? ''))
    if (typeof record.image !== 'string' || record.image === '') {
      throw new GenesisError(`Record ${id} has no image yet.`, 'NOT_FOUND')
    }
    const file = path.resolve(this.dataDir, record.image)
    const root = path.resolve(this.imagesDir) + path.sep
    if (!file.startsWith(root)) throw new GenesisError('Invalid image path.', 'NOT_FOUND')
    try {
      return { data: await fsp.readFile(file), mediaType: 'image/png', record }
    } catch {
      throw new GenesisError(`Missing image file for record ${id}.`, 'NOT_FOUND')
    }
  }

  async downloadRecord(id, format) {
    await this.ready()
    const record = this.#record(String(id ?? ''))
    if (format === 'gvl') {
      if (record.gvl === null) throw new GenesisError('No GVL to export for this record.', 'NOT_FOUND')
      return {
        text: `${JSON.stringify(record.gvl, null, 2)}\n`,
        filename: `genesis-${record.id}.gvl.json`,
        mediaType: 'application/json; charset=utf-8',
      }
    }
    if (format === 'png') {
      const { data } = await this.readRecordImage(record.id)
      return { data, filename: `genesis-${record.id}.png`, mediaType: 'image/png' }
    }
    if (format === 'ora') {
      if (record.gvl === null) throw new GenesisError('No GVL to export for this record.', 'NOT_FOUND')
      const specPath = path.join(this.tmpDir, `ora-spec-${Date.now().toString(36)}-${crypto.randomBytes(3).toString('hex')}.json`)
      const outPath = path.join(this.tmpDir, `ora-out-${Date.now().toString(36)}-${crypto.randomBytes(3).toString('hex')}.ora`)
      const mergedPath = typeof record.image === 'string' && record.image.startsWith('images/')
        ? path.join(this.dataDir, record.image) : null
      try {
        await fsp.writeFile(specPath, JSON.stringify(record.gvl), 'utf8')
        const args = ['-m', 'genesis_engine.ora_export', specPath, outPath]
        if (mergedPath !== null && existsSync(mergedPath)) args.push(mergedPath)
        await this.#spawnPython(args)
        const data = await fsp.readFile(outPath)
        return { data, filename: `genesis-${record.id}.ora`, mediaType: 'application/x-openraster' }
      } finally {
        await fsp.unlink(specPath).catch(() => {})
        await fsp.unlink(outPath).catch(() => {})
      }
    }
    throw new GenesisError('Unknown export format.', 'BAD_REQUEST')
  }
}

export { errorInfo }
