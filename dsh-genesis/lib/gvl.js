import { zh, zhLabels } from './lexicon.js'
/**
 * Genesis GVL helpers: validation, tolerant plan parsing, and the planning
 * prompt. No I/O and no DSH imports here so the module can be unit-tested
 * with plain Node.
 */
import { NINE_LESSON_HINTS } from './artCurriculum.js'

export const GVL_VERSION = '1.1'
export const GVL_LEGACY_VERSION = '1.0'
export const PLANNER_PROTOCOL_VERSION = 'r5.1'
export const MIN_SIDE = 64
export const MAX_SIDE = 1536
export const MAX_LAYERS = 160
export const MAX_PROMPT_CHARS = 4000
export const MAX_PLAN_CHARS = 200000
export const MAX_HISTORY = 300

export const RENDER_STYLES = Object.freeze([
  { id: 'none', labelZh: zhLabels['style.none'], labelEn: 'Original' },
  { id: 'woodcut', labelZh: zhLabels['style.woodcut'], labelEn: 'Woodcut' },
  { id: 'ink', labelZh: zhLabels['style.ink'], labelEn: 'Ink wash' },
  { id: 'papercut', labelZh: zhLabels['style.papercut'], labelEn: 'Papercut' },
  { id: 'pixel', labelZh: zhLabels['style.pixel'], labelEn: 'Pixel art' },
  { id: 'scifi', labelZh: zhLabels['style.scifi'], labelEn: 'Sci-fi concept' },
  { id: 'abstract', labelZh: zhLabels['style.abstract'], labelEn: 'Abstract composition' },
  { id: 'watercolor', labelZh: zhLabels['style.watercolor'], labelEn: 'Watercolor' },
  { id: 'oil', labelZh: zhLabels['style.oil'], labelEn: 'Impasto oil' },
  { id: 'cel', labelZh: zhLabels['style.cel'], labelEn: 'Cel comic' },
  { id: 'minimal', labelZh: zhLabels['style.minimal'], labelEn: 'Minimal flat' },
])
export const RENDER_STYLE_IDS = RENDER_STYLES.map((entry) => entry.id)
export const POST_LAYER_TYPES = Object.freeze(['bloom', 'saturation', 'contrast', 'vignette', 'grain', 'tint'])
// R14 creation paths. 2D painting is the default for NEW plans only; old GVLs
// without a creationMode are never rewritten.
export const CREATION_MODES = Object.freeze([
  { id: 'paint2d', labelZh: zhLabels['compose.creation.paint2d'], labelEn: '2D painting' },
  { id: 'assist3d', labelZh: zhLabels['compose.creation.assist3d'], labelEn: '3D-assisted 2D painting' },
  { id: 'render3d', labelZh: zhLabels['compose.creation.render3d'], labelEn: '3D render (3D figures, 2D backdrop)' },
])
export const CREATION_MODE_IDS = CREATION_MODES.map((x) => x.id)

export function normalizeCreationMode(value, fallback = 'paint2d') {
  if (value === undefined || value === null || value === '') return fallback
  const v = String(value).trim().toLowerCase()
  if (!CREATION_MODE_IDS.includes(v)) throw new GenesisError(`Unknown creation mode ${JSON.stringify(value)}. Choose from ${CREATION_MODE_IDS.join(', ')}.`, 'BAD_CREATION_MODE')
  return v
}

/** Set top-level creationMode and map every figure renderer consistently.
 * Only new model plans or an explicit user switch call this; historical GVLs
 * without creationMode are left untouched. */
export function applyCreationModeToSpec(spec, mode) {
  const m = normalizeCreationMode(mode)
  if (!isPlainObject(spec)) return 0
  spec.creationMode = m
  const target = m === 'paint2d' ? 'paint2d' : m === 'assist3d' ? 'assist3d' : 'blender'
  let n = 0
  const walk = (ls) => { for (const l of Array.isArray(ls) ? ls : []) {
    if (!isPlainObject(l)) continue
    if (l.type === 'figure') { l.renderer = target; n++ }
    if (l.type === 'group') walk(l.layers)
  } }
  walk(spec.layers)
  return n
}


/** Short, style-specific art direction mixed into the planner prompt. */
export const STYLE_GUIDANCE = Object.freeze({
  none: 'Preserve the subject, with distinct foreground, middle distance and background under believable light.',
  woodcut: 'Use three or four values, a strong silhouette, broad paper reserves and few gradients.',
  ink: 'Balance dense and pale ink against empty space. Leave breathing room for mist.',
  papercut: 'Cut simple, complete silhouettes in clearly overlapping planes.',
  pixel: 'Block out shapes on the grid. Avoid tiny textures.',
  scifi: 'Use the same mechanical vocabulary for subject, props and setting. Include bevels, panels, recessed seams and functional parts. Localize glow and reflections, grounding shadows and depth.',
  abstract: 'Rebuild the recognizable shapes and palette using displaced geometry and negative space.',
  watercolor: 'Use thin translucent washes, soft edges, paper reserves and a few dark wet edges.',
  oil: 'Use saturated but controlled blocks of light and shadow with thick directional strokes.',
  cel: 'Draw clear contours, expressive silhouettes and a few flat tones with minimal gradients and noise.',
  minimal: 'Choose three or four flat colors, generous empty space and one geometric focus. Remove clutter.',
})

/** Whole-scene style design: main, secondary and environment share one language. */
export const SCENE_LANGUAGE_HINTS = Object.freeze([
  'Coordinate the silhouette, secondary proportions, ground, architecture and distance in one visual style.',
  'Design the subject, props and setting first. Follow with materials and functional parts, one key light, local fill, contact shadows and depth.',
  'Adapt composition to the story. Use group target and center to set hierarchy, keep surroundings quiet and preserve requested colors and identity.',
])


export function normalizeRenderStyle(value, fallback = 'none') {
  if (value === undefined || value === null || value === '') return fallback
  if (typeof value !== 'string' || !RENDER_STYLE_IDS.includes(value)) {
    throw new GenesisError(`Unknown style ${JSON.stringify(value)}. Choose from ${RENDER_STYLE_IDS.join(', ')}.`, 'BAD_STYLE')
  }
  return value
}

/**
 * Short Chinese landscape prompts go straight to the dedicated deterministic
 * shanshui generator. Explicit non-landscape subjects keep the generic planner.
 */
function isPureLandscapeScope(prompt) {
  // Generic content-scope decision: a prompt may take the local landscape path
  // only when ALL its substantive tokens are natural-scene vocabulary.  This
  // is a whitelist, not an object blacklist.  A time-only modifier therefore
  // cannot turn an arbitrary subject into a landscape; any leftover subject
  // token goes to the normal general planner.
  const text = String(prompt ?? '').trim()
  if (text === '' || text.length > 140) return false
  const negative = new RegExp(zh.prompts.negative, 'gu')
  let withoutPeople = text.replace(negative, '').replace(new RegExp(zh.prompts.empty, 'gu'), '')
  withoutPeople = withoutPeople.replace(new RegExp(zh.prompts.remote, 'gu'), '')
  // Leading requests to draw a scene do not introduce a new subject.
  // Remove only the command prefix so the free route remains predictable.
  // boilerplate; substantive subject/style words are untouched.
  withoutPeople = withoutPeople.replace(new RegExp(zh.prompts.request, 'u'), '')
  const cleaned = withoutPeople.replace(new RegExp(zh.punctuation.scene, 'g'), '')
  if (cleaned === '') return false
  const words = zh.prompts.landscapeWords
  let ok=[true]; // dp prefix segmentation
  for(let i=0;i<cleaned.length;i++) ok[i+1]=false
  for(let i=0;i<cleaned.length;i++) if(ok[i]) for(const w of words) if(cleaned.startsWith(w,i)) ok[i+w.length]=true
  if(!ok[cleaned.length]) return false
  // anchor required (all anchors are natural scene terms; not time alone)
  const anchors=new RegExp(zh.prompts.anchors)
  return anchors.test(cleaned)
}

/** OLD free-route eligibility, retained ONLY as a confirmation classifier.
 * It must never route to landscape directly: it is too permissive and would
 * swallow mixed subjects (e.g. people beside a lake). If an old-eligible
 * prompt is not pure under the new scope, service.plan asks explicit
 * confirmation before any paid LLM call. */
export function wasLegacyFreeLandscape(prompt) {
  let text = String(prompt ?? '').trim()
  if (text === '' || text.length > 120) return false
  text = text.replace(new RegExp(zh.prompts.legacyNegative, 'gu'), '')
  if (new RegExp(zh.prompts.legacyStyle).test(text)) return false
  const landscape = new RegExp(zh.prompts.legacyNature).test(text)
  const nonLandscape = new RegExp(zh.prompts.legacyOther).test(text)
  return landscape && !nonLandscape
}

function isEnglishLandscapeScope(prompt) {
  const raw = String(prompt ?? '').trim().toLowerCase()
  if (raw === '' || raw.length > 140 || /[^\x00-\x7f]/.test(raw)) return false
  let text = raw.replace(/\b(?:no|without|not any)\s+(?:any\s+)?(?:people|person|humans?|human beings?|figures?|characters?|boats?)\b/g, ' ').replace(/\bno one\b/g, ' ')
  text = text.replace(/[’']s\b/g, '').replace(/[^a-z]+/g, ' ').trim()
  const toks = text.split(/\s+/).filter(Boolean); if (!toks.length) return false
  const allowed = new Set(["generate", "create", "paint", "draw", "make", "render", "show", "give", "me", "please", "one", "a", "an", "the", "of", "in", "on", "at", "by", "under", "over", "with", "and", "or", "from", "to", "across", "through", "against", "into", "onto", "above", "below", "between", "among", "amid", "is", "are", "was", "were", "be", "being", "been", "it", "its", "this", "that", "these", "those", "there", "here", "only", "just", "very", "more", "most", "less", "least", "no", "without", "not", "any", "some", "all", "one", "two", "empty", "deserted", "quiet", "silent", "serene", "calm", "peaceful", "gentle", "soft", "mild", "vast", "wide", "broad", "deep", "shallow", "low", "high", "distant", "far", "nearby", "near", "small", "little", "tiny", "grand", "great", "beautiful", "scenic", "natural", "wild", "clear", "bright", "dark", "pale", "golden", "red", "green", "blue", "white", "gray", "grey", "purple", "pink", "orange", "yellow", "silver", "warm", "cool", "cold", "crisp", "fresh", "wet", "dry", "snowy", "misty", "foggy", "rainy", "sunlit", "moonlit", "starry", "overcast", "cloudy", "still", "frozen", "hazy", "early", "late", "morning", "noon", "afternoon", "evening", "night", "dawn", "sunrise", "sunset", "sundown", "dusk", "twilight", "daybreak", "first", "light", "sun", "sunlight", "moon", "moonlight", "starlight", "star", "stars", "sky", "skies", "cloud", "clouds", "mist", "fog", "haze", "rain", "rains", "rainfall", "snow", "snows", "ice", "frost", "dew", "wind", "breeze", "winds", "wave", "waves", "water", "lake", "lakes", "pond", "ponds", "river", "rivers", "stream", "streams", "creek", "waterfall", "sea", "ocean", "seaside", "coast", "coastline", "shore", "beach", "bay", "mountain", "mountains", "peak", "peaks", "ridge", "ridges", "hill", "hills", "valley", "valleys", "canyon", "canyons", "cliff", "cliffs", "forest", "forests", "tree", "trees", "wood", "woods", "meadow", "meadows", "grass", "grassland", "field", "fields", "plain", "plains", "prairie", "desert", "deserts", "dune", "dunes", "glacier", "glaciers", "snowfield", "snowfields", "horizon", "horizons", "reflection", "reflections", "shadow", "shadows", "silhouette", "silhouettes", "ray", "rays", "beam", "beams", "glow", "glows", "expanse", "wilderness", "landscape", "landscapes", "scenery", "scenic", "view", "views", "unpeopled", "uninhabited", "desolate", "barren", "around", "nobody", "nothing"])
  if (toks.some(t => !allowed.has(t))) return false
  const anchors = new Set(['mountain','mountains','peak','peaks','ridge','ridges','hill','hills','valley','valleys','canyon','canyons','cliff','cliffs','lake','lakes','pond','ponds','river','rivers','stream','streams','creek','waterfall','sea','ocean','coast','coastline','shore','beach','bay','forest','forests','tree','trees','wood','woods','meadow','meadows','grass','grassland','field','fields','plain','plains','prairie','desert','deserts','dune','dunes','glacier','glaciers','snowfield','snowfields','horizon','horizons','sky','skies','cloud','clouds','mist','fog','haze','rain','snow','ice','frost','dew','sun','moon','sunlight','moonlight','starlight','star','stars','wind','breeze','wave','waves'])
  return toks.some(t => anchors.has(t))
}

export function isLandscapePrompt(prompt) {
  // Strict content scope only: all-Chinese or all-English natural-scene tokens.
  // Mixed subject/relationship prompts go to the general planner; no old
  // whole-prompt fallback remains (it used to swallow people by the lake).
  return isPureLandscapeScope(prompt) || isEnglishLandscapeScope(prompt)
}

/** Content-driven landscape wrapper. Style is exactly the user's pick (default none). */
export function buildLandscapeGvl({ prompt, width, height, seed, style = 'none', creationMode = 'paint2d' }) {
  return {
    gvl: '1.1',
    name: 'Landscape light and terrain',
    description: `Local landscape: ${String(prompt).trim().slice(0, 80)}`,
    canvas: { width, height, background: '#d9e3ea', supersample: 1 },
    seed,
    render_style: normalizeRenderStyle(style ?? 'none'),
    layers: [],
    post: [],
    creationMode: normalizeCreationMode(creationMode),
    landscape: { prompt: String(prompt).trim(), algo: 'theory-v2' },
  }
}

/** The actual PNG dimensions: fit box when present, otherwise the design canvas. */
export function gvlOutputSize(spec) {
  const fit = isPlainObject(spec?.fit) ? spec.fit : null
  return {
    width: fit && Number.isInteger(fit.width) ? fit.width : (spec?.canvas?.width ?? DEFAULTS.width),
    height: fit && Number.isInteger(fit.height) ? fit.height : (spec?.canvas?.height ?? DEFAULTS.height),
  }
}

/**
 * Pick ids to evict when the number of *successful* records exceeds `limit`.
 * Failures and drafts have a separate bucket and never count against the
 * finished-work cap. The newest finished work and all favourites are protected;
 * the oldest eligible finished works go first. Returns ids in eviction order.
 */
export function pickHistoryEvictions(records, limit = MAX_HISTORY) {
  if (!Array.isArray(records)) return []
  const finished = records
    .map((record, index) => ({ record, index }))
    .filter(({ record }) => record?.status === 'done')
  const overflow = finished.length - limit
  if (overflow <= 0) return []
  let newestIndex = -1
  let newestAt = -Infinity
  for (const item of finished) {
    const t = Date.parse(item.record?.createdAt ?? '')
    const time = Number.isFinite(t) ? t : 0
    if (time > newestAt || (time === newestAt && (newestIndex === -1 || item.index < newestIndex))) {
      newestAt = time; newestIndex = item.index
    }
  }
  const candidates = finished.filter(({ record, index }) =>
    record.favorite !== true && index !== newestIndex)
  candidates.sort((a, b) => {
    const ta = Date.parse(a.record?.createdAt ?? '')
    const tb = Date.parse(b.record?.createdAt ?? '')
    const va = Number.isFinite(ta) ? ta : 0
    const vb = Number.isFinite(tb) ? tb : 0
    return (va - vb) || (b.index - a.index)
  })
  return candidates.slice(0, overflow).map((entry) => entry.record.id)
}

export const DEFAULTS = Object.freeze({
  seed: 20261221,
  width: 1280,
  height: 720,
  supersample: 2,
})

/** Error carrying a stable code and optional attached record. */
export class GenesisError extends Error {
  constructor(message, code = 'GENESIS_ERROR', extra = {}) {
    super(message)
    this.name = 'GenesisError'
    this.code = code
    for (const [key, value] of Object.entries(extra)) {
      if (value !== undefined) this[key] = value
    }
  }
}

export function errorInfo(error) {
  const code = typeof error?.code === 'string' && error.code !== '' ? error.code : 'GENESIS_ERROR'
  const message = error instanceof Error ? error.message : String(error ?? 'Unknown error')
  return { code, message }
}

export function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

export function cloneJson(value) {
  return JSON.parse(JSON.stringify(value))
}

/** Deterministic serialization used to compare two GVL specs. */
export function stableStringify(value) {
  if (Array.isArray(value)) return `[${value.map(stableStringify).join(',')}]`
  if (isPlainObject(value)) {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${stableStringify(value[key])}`).join(',')}}`
  }
  return JSON.stringify(value) ?? 'null'
}

function toInteger(value, name) {
  if (typeof value === 'string' && /^-?\d+$/.test(value.trim())) value = Number(value)
  if (typeof value !== 'number' || !Number.isFinite(value) || !Number.isInteger(value)) {
    throw new GenesisError(`${name} must be an integer.`, 'BAD_SETTINGS')
  }
  return value
}

/** Validate UI controls. Missing fields fall back to `base` or DEFAULTS. */
export function normalizeSettings(input = {}, base = DEFAULTS) {
  const seed = toInteger(input.seed ?? base.seed, 'seed')
  const width = toInteger(input.width ?? base.width, 'Width')
  const height = toInteger(input.height ?? base.height, 'Height')
  const supersample = toInteger(input.supersample ?? base.supersample, 'supersample')
  if (seed < 0 || seed > 2147483647) throw new GenesisError('The seed must be between 0 and 2147483647.', 'BAD_SETTINGS')
  for (const [label, side] of [['Width', width], ['Height', height]]) {
    if (side < MIN_SIDE || side > MAX_SIDE) {
      throw new GenesisError(`${label} must be in the range ${MIN_SIDE}–${MAX_SIDE} pixels.`, 'BAD_SETTINGS')
    }
  }
  if (supersample !== 1 && supersample !== 2) throw new GenesisError('Supersample must be 1 or 2.', 'BAD_SETTINGS')
  return { seed, width, height, supersample }
}

export function normalizePrompt(value) {
  if (typeof value !== 'string') throw new GenesisError('Enter a scene description.', 'BAD_REQUEST')
  const prompt = value.trim()
  if (prompt === '') throw new GenesisError('The description cannot be empty.', 'BAD_REQUEST')
  if (prompt.length > MAX_PROMPT_CHARS) {
    throw new GenesisError(`Description too long (${prompt.length} characters, maximum ${MAX_PROMPT_CHARS}).`, 'BAD_REQUEST')
  }
  return prompt
}

/**
 * Validate a GVL object loosely. The Python engine remains the authority on
 * layer semantics; this guards the plugin against absurd canvas sizes and
 * malformed structure before spending a render.
 *
 * `overrides` may carry seed/width/height/supersample from the UI controls.
 */
export function normalizeGvl(raw, overrides = {}) {
  let spec = raw
  if (typeof spec === 'string') {
    try {
      spec = JSON.parse(spec)
    } catch (error) {
      throw new GenesisError(`Invalid GVL JSON (${error.message})`, 'BAD_GVL')
    }
  }
  if (!isPlainObject(spec)) throw new GenesisError('GVL must be a JSON object.', 'BAD_GVL')
  spec = cloneJson(spec)

  if (typeof spec.gvl !== 'string' || !/^1\./.test(spec.gvl)) {
    throw new GenesisError('Specify a 1.x version at the top level, for example "gvl": "1.0".', 'BAD_GVL')
  }
  if (!isPlainObject(spec.canvas)) throw new GenesisError('GVL requires a canvas object with dimensions and a background.', 'BAD_GVL')
  if (spec.canvas.background !== undefined && typeof spec.canvas.background !== 'string' && !Array.isArray(spec.canvas.background)) {
    throw new GenesisError('canvas.background must be a color string or array.', 'BAD_GVL')
  }
  const designWidth = spec.canvas.width ?? DEFAULTS.width
  const designHeight = spec.canvas.height ?? DEFAULTS.height
  const existingFit = spec.fit
  if (existingFit !== undefined && (!isPlainObject(existingFit) || existingFit.mode !== 'contain')) {
    throw new GenesisError('fit must be an object with width, height and mode "contain".', 'BAD_GVL')
  }
  const current = {
    seed: spec.seed ?? DEFAULTS.seed,
    width: existingFit?.width ?? designWidth,
    height: existingFit?.height ?? designHeight,
    supersample: spec.canvas.supersample ?? 1,
  }
  const wanted = {}
  for (const key of ['seed', 'width', 'height', 'supersample']) {
    if (overrides[key] !== undefined && overrides[key] !== null && overrides[key] !== '') wanted[key] = overrides[key]
  }
  const settings = normalizeSettings({ ...current, ...wanted })
  const design = normalizeSettings({
    seed: settings.seed, supersample: settings.supersample,
    width: designWidth, height: designHeight,
  })
  spec.seed = settings.seed
  const styleValue = overrides.style !== undefined ? overrides.style : spec.render_style
  if (styleValue !== undefined) spec.render_style = normalizeRenderStyle(styleValue, 'none')
  else delete spec.render_style
  const useFit = overrides.fit === true || (overrides.fit === undefined && existingFit !== undefined)
  if (useFit) {
    spec.fit = {
      width: settings.width, height: settings.height, mode: 'contain',
      ...(isPlainObject(existingFit) && existingFit.background !== undefined ? { background: existingFit.background } : {}),
    }
    spec.canvas.width = design.width
    spec.canvas.height = design.height
  } else {
    delete spec.fit
    spec.canvas.width = settings.width
    spec.canvas.height = settings.height
  }
  spec.canvas.supersample = settings.supersample

  if (!Array.isArray(spec.layers)) throw new GenesisError('GVL requires a layers array.', 'BAD_GVL')
  if (spec.layers.length > MAX_LAYERS) {
    throw new GenesisError(`Too many layers (${spec.layers.length}, maximum ${MAX_LAYERS}).`, 'BAD_GVL')
  }
  if (spec.layers.some((layer) => !isPlainObject(layer) || typeof layer.type !== 'string' || layer.type === '')) {
    throw new GenesisError('Each layer must be an object with a string type.', 'BAD_GVL')
  }
  if (spec.post !== undefined && !Array.isArray(spec.post)) throw new GenesisError('post must be an array.', 'BAD_GVL')
  if (Array.isArray(spec.post)) {
    for (let i = 0; i < spec.post.length; i++) {
      if (!isPlainObject(spec.post[i])) throw new GenesisError(`post[${i}] must be an object.`, 'BAD_GVL')
    }
  }
  if (spec.palette !== undefined && !isPlainObject(spec.palette)) throw new GenesisError('palette must be an object.', 'BAD_GVL')
  if (spec.vars !== undefined && !isPlainObject(spec.vars)) throw new GenesisError('vars must be an object.', 'BAD_GVL')
  // Real planner compatibility: a legal post effect (e.g. bloom) was placed in
  // layers. Move only known post effects; unknown operators must still reach
  // the engine and fail with a clear "unknown layer type".
  if (Array.isArray(spec.layers)) {
    const kept = []; const moved = []
    for (let i = 0; i < spec.layers.length; i++) {
      const layer = spec.layers[i]
      if (isPlainObject(layer) && POST_LAYER_TYPES.includes(layer.type) && layer.sdf === undefined && layer.field === undefined) {
        if (!Array.isArray(spec.post)) spec.post = []
        spec.post.push({ ...layer })
        moved.push({ index: i, type: layer.type })
      } else kept.push(layer)
    }
    if (moved.length > 0) {
      spec.layers = kept
      spec.compatibility = { ...(isPlainObject(spec.compatibility) ? spec.compatibility : {}), movedPostFromLayers: moved }
    }
  }
  // Tolerant aliases written by real planners: boolean/false numeric dither.
  if (spec.dither === false || spec.dither === null) spec.dither = 0
  else if (spec.dither === true) spec.dither = 0.5
  else if (typeof spec.dither === 'string' && spec.dither.trim() !== '' && Number.isFinite(Number(spec.dither))) spec.dither = Number(spec.dither)
  if (spec.dither !== undefined && (typeof spec.dither !== 'number' || !Number.isFinite(spec.dither) || spec.dither < 0)) {
    throw new GenesisError('dither must be a nonnegative number.', 'BAD_GVL')
  }
  // Compatibility migration seen in real model plans: an SDF layer wrote a
  // stroke COLOUR in `stroke` and put the width in `stroke_width`. The engine's
  // `stroke` is numeric width; move the numeric width over (never modifies the
  // record's original failed draft, which is preserved separately).
  if (Array.isArray(spec.layers)) {
    for (const layer of spec.layers) {
      if (!isPlainObject(layer)) continue
      if (layer.type === 'sdf' && typeof layer.stroke === 'string' && !Number.isFinite(Number(layer.stroke))) {
        const width = Number(layer.stroke_width)
        if (Number.isFinite(width) && width > 0) layer.stroke = width
        else delete layer.stroke
      }
      // Real plans occasionally write a field layer as a constant tint
      // (color+alpha, no field). A constant 1 field is its unambiguous meaning.
      if (layer.type === 'field' && layer.field === undefined && (layer.color !== undefined || Array.isArray(layer.colors) || layer.color_a !== undefined)) {
        layer.field = '1'
      }
      // Planners sometimes write a numeric degree angle in `direction`; the
      // engine's degree-valued field is `angle`.
      if (layer.type === 'gradient' && layer.direction !== undefined && layer.direction !== null) {
        const d = Number(layer.direction)
        if (!['vertical', 'horizontal', 'diagonal'].includes(String(layer.direction)) && Number.isFinite(d)) {
          layer.angle = d
          delete layer.direction
        }
      }
    }
  }
  return spec
}

/**
 * Detect suspicious post values without mutating the caller's spec.
 * A suggestion is explicit and revertible; user hand-written GVL is never
 * silently changed. Only the automatic plan path may apply it as a new
 * version, keeping the original plan version for rollback.
 */
export function postFixSuggestions(spec) {
  const out = []
  const post = Array.isArray(spec?.post) ? spec.post : []
  for (let i = 0; i < post.length; i++) {
    const effect = post[i]
    if (!isPlainObject(effect)) continue
    if (effect.type === 'contrast' && typeof effect.amount === 'number' && effect.amount < 0.5) {
      out.push({ code: 'LOW_CONTRAST', path: ['post', i, 'amount'], from: effect.amount,
        to: 1.0, label: 'Contrast too low. A factor of 0.04 leaves only 4% of the contrast.' })
    }
  }
  return out
}

export function applyPostFixSuggestions(spec, suggestions) {
  const copy = cloneJson(spec)
  let changed = 0
  for (const s of suggestions ?? []) {
    if (!Array.isArray(s.path)) continue
    let target = copy
    for (let i = 0; i < s.path.length - 1; i++) target = target?.[s.path[i]]
    if (target !== undefined && target !== null) { target[s.path[s.path.length - 1]] = s.to; changed++ }
  }
  return { spec: copy, changed }
}

/** Pull settings out of a (already normalized) GVL. */
export function settingsOfGvl(spec) {
  const size = gvlOutputSize(spec)
  return {
    seed: spec.seed,
    width: size.width,
    height: size.height,
    supersample: spec.canvas.supersample,
  }
}

/** Remove // and block comments plus trailing commas outside JSON strings. */
function stripJsonNoise(input) {
  let out = ''
  let inString = false
  let escaped = false
  for (let i = 0; i < input.length; i++) {
    const ch = input[i]
    if (inString) {
      out += ch
      if (escaped) escaped = false
      else if (ch === '\\') escaped = true
      else if (ch === '"') inString = false
      continue
    }
    if (ch === '"') {
      inString = true
      out += ch
      continue
    }
    if (ch === '/' && input[i + 1] === '/') {
      while (i < input.length && input[i] !== '\n') i++
      out += '\n'
      continue
    }
    if (ch === '/' && input[i + 1] === '*') {
      i += 2
      while (i < input.length && !(input[i] === '*' && input[i + 1] === '/')) i++
      i++
      continue
    }
    out += ch
  }
  return out.replace(/,\s*([}\]])/g, '$1')
}

function tryParse(text) {
  try {
    return { ok: true, value: JSON.parse(text) }
  } catch (error) {
    return { ok: false, error }
  }
}

/**
 * Tolerant parser for the planner's reply: accepts a bare JSON object, a
 * fenced block, prose around a single object, and comments/trailing commas.
 */
export function parseGvlText(text) {
  if (typeof text !== 'string') throw new GenesisError('The planner returned no text.', 'PLAN_BAD_JSON')
  const raw = text.replace(/^\uFEFF/, '').trim()
  if (raw === '') throw new GenesisError('The planner returned an empty response.', 'PLAN_BAD_JSON')
  if (raw.length > MAX_PLAN_CHARS) {
    throw new GenesisError('Planner output exceeds the parsing limit.', 'PLAN_BAD_JSON')
  }

  const candidates = []
  const fence = /```(?:json)?\s*([\s\S]*?)```/i.exec(raw)
  if (fence !== null) candidates.push(fence[1].trim())
  candidates.push(raw)
  const first = raw.indexOf('{')
  const last = raw.lastIndexOf('}')
  if (first !== -1 && last > first) candidates.push(raw.slice(first, last + 1))

  let lastError
  for (const candidate of candidates) {
    if (candidate === '') continue
    const direct = tryParse(candidate)
    if (direct.ok) return direct.value
    lastError = direct.error
    const cleaned = stripJsonNoise(candidate)
    if (cleaned !== candidate) {
      const second = tryParse(cleaned)
      if (second.ok) return second.value
      lastError = second.error
    }
  }
  const detail = lastError instanceof Error ? lastError.message : 'Unknown reason'
  throw new GenesisError(`The planner returned invalid GVL JSON (${detail}).`, 'PLAN_BAD_JSON')
}

export function normalizeUsage(usage) {
  if (!isPlainObject(usage)) return null
  const out = {}
  for (const key of ['inputTokens', 'outputTokens', 'totalTokens', 'cacheReadTokens', 'cacheWriteTokens', 'reasoningTokens']) {
    if (typeof usage[key] === 'number' && Number.isFinite(usage[key])) out[key] = usage[key]
  }
  if (out.totalTokens === undefined && (out.inputTokens !== undefined || out.outputTokens !== undefined)) {
    out.totalTokens = (out.inputTokens ?? 0) + (out.outputTokens ?? 0)
  }
  return Object.keys(out).length === 0 ? null : out
}

/** Two-color / multi-stop gradient is the backbone of nearly every GVL scene. */
export const PLAN_SYSTEM_PROMPT = `You plan renderable Genesis Studio scenes from user descriptions. Output only one valid GVL 1.1 JSON object with "gvl":"1.1". No Markdown, extra prose, comments, code, files, external URLs, imports or network operations. Escape strings correctly.
Honor the requested subjects, relationships, colors, materials, viewpoint and lighting. Meet the required structure. Use the exact requested canvas, seed and supersample. Paint in layers from background to details. Aim for 6 to 24 layers, at most 40.

Scene fields
- gvl, name, description, style, canvas, seed, palette, vars, anchors, masks, layers, connections, poses, post, dither, art.
- canvas has integer width and height from 64 to 1536, background color and supersample 1 or 2.
- Colors accept #rrggbb, #rgb, a palette key or RGB arrays in 0..1 or 0..255. Use separate opacity for transparency. Blend modes are normal, add, screen, multiply and overlay.
- Use only supported numeric expressions for field, sdf and alpha. Coordinates x,y are logical pixels. u,v are normalized with v=0 at the top. Available variables include aspect,W,H,seed,pi, pal["key"], vars and anchors["key"]. Use arithmetic and masks rather than JavaScript ternaries.
Functions include sin, cos, tan, exp, log, sqrt, abs, min, max, clip, floor, ceil, round, arctan2, hypot, step(edge,x), smoothstep, mix, luma, mirror_y(y,axis), mirror_x(v,axis)
noise(x,y,seed=0), fbm(x,y,octaves=5,lacunarity=2.0,gain=0.5,seed=0), ridge(...), turbulence(...)
SDF: sd_circle(x,y,cx,cy,r), sd_box(x,y,cx,cy,hw,hh), sd_roundbox(x,y,cx,cy,hw,hh,r), sd_ring(x,y,cx,cy,r,width), sd_segment(x,y,ax,ay,bx,by), sd_ellipse(x,y,cx,cy,rx,ry), sd_triangle(x,y,ax,ay,bx,by,cx,cy), sd_polygon(x,y,[[x0,y0],...]), sd_polyline(x,y,[[x0,y0],...]), sd_capsule(x,y,ax,ay,bx,by,r), sd_bezier(x,y,x0,y0,x1,y1,x2,y2,x3,y3,steps=18), sd_arc(x,y,cx,cy,r,a0,a1), sd_ellipse_rot(x,y,cx,cy,rx,ry,deg), rot_x(x,y,cx,cy,deg), rot_y(x,y,cx,cy,deg), polar_r(x,y,cx,cy), polar_a(x,y,cx,cy), smin(a,b,k)

Layer rules
- Layers are drawn in array order, last on top. Each has type and optional id, visible, opacity in 0..1 and blend.
- gradient uses stops:[[position,color],...], direction vertical, horizontal or diagonal, or angle in degrees (0 down, 90 right). A radial gradient uses kind:"radial", center:[u,v] and radius.
- solid uses color and alpha. field uses field with colors:[[value,color],...] or color_a,color_b,lo,hi or a single color, and optional alpha.
- sdf is a signed distance in pixels. Negative is inside. Use boundary-y to fill below the boundary. Include fill and optional stroke width, stroke_color, aa, mask and shade:{light:[x,y,z],depth,ambient,strength,specular,shininess}. In 1.1 stroke and fill can coexist. For outline alone use fill:"none". Detail supports bevel, bevel_color, bevel_strength, seams, rivets and glow.
- path uses absolute pixel commands [["M",x,y],["L",x,y],["C",x1,y1,x2,y2,x,y],["Z"]]. Use only uppercase M,L,C,Z with finite values. Close every filled subpath with Z. Multiple filled subpaths form a union. For open lines use fill:"none", stroke color and stroke_width (number or up to 64 widths along arc length). Favor cubic curves for organic contours.
- Name masks in top-level masks. Plain expressions give coverage in 0..1. Use {sdf:"..."} for negative-inside distances. Reference an existing mask or earlier layer by name, !name or {ref:"name",invert:true}. Never use forward references, placeholders or invisible solids. Share a single window mask between view, trim and foreground. For known horizonY use sky coverage clip((horizonY-y)/2,0,1), sea coverage clip((y-horizonY)/2,0,1), clipped further to the shore. Put reflections above sea, confined to its mask. Use mirror_y(y,anchors["waterline"]) and subtle perspective ripples.
- group has name,layers,optional target:{center:[u,v],width,rotation,skew,priority},groundShadow:{opacity,widthScale,height,offsetY,color},mask. Give all components one un-nested group with canvas coordinates. Width is the unrotated canvas fraction. Rotation and horizontal skew are distinct angles. Match each exact layout name and let the service apply target once. Add groundShadow only to grounded objects, near their base, widthScale 0.5 to 0.9 and height at most 0.04.
- figure is mandatory for humans. Never build a person from SDF primitives. Provide id,name,joints with normalized head,neck,chest,pelvis and left/right shoulder,elbow,wrist,hip,knee,ankle using _l and _r. Use radii and IK lengths as fractions of canvas height. Set colors:{skin,shirt,pants,hair,shoe,belt}, facing:left/right/back, ik:[{root,joint,end,target:[u,v],lengths:[upper,lower],bend:1}], support:[[u,v],...]. A named pose can reference top-level poses. Align face and shoes, slope shoulders, expose hands, bend elbows and knees, keep soles planted with projected mass over support. Use paintHair:"long" and hairSway for long hair. No duplicate hair layer or bright halo. Use short internal rim highlights. Preserve a requested visible sun. Transform a figure via a parent group.
- For a grip use renderer:"paint2d" and figure hold:{object:"box",bounds:[x0,y0,x1,y1],hands:{r:{mode:"support_bottom",anchor:[u,v],thumb_side:"right",fingers:4},l:{mode:"wrap_corner",corner:"left",anchor:[u,v],thumb_side:"left",fingers:3}}}. Render the real referenced group after the figure. Put the palm under the base and wrap digits naturally. Honor single or two-handed requests.
- For explicit cross-object contact only, use top-level connections:[{a,b,aPart,bPart,maxGap:2}]. Reference existing top-level group or figure names and real part ids, e.g. hand_r, shoulder_l. Place reachable IK targets together. Do not fake contact using shadows or layer order. Share anchors within one group.
- stars uses count,seed,x_range,y_range,radius,brightness,color. text uses text,x,y,size,font (sans,serif,songti,arial),color,anchor,align,spacing,tracking. blur uses radius.
- Use raycast3d sparingly for explicit 3D requests. Supply camera:{position,look_at,fov_deg},sky:{stops,glow},ambient,exposure, directional or point lights, materials with albedo,roughness,metal,emissive, and objects of shape plane,sphere,box,torus,capsule or ellipsoid with material.
- In scifi scenes mark natural surfaces material skin, water, sky, hair, cloth, foliage or protect:true. Use metal, glass, rubber and mechanical detail for appropriate parts and surroundings.
- Optional art combines light:{color,strength},ambient:{color,strength},haze:{color,amount,horizon,band},focus:{center,inner,outer,amount}. Use a shared horizon, limited highlights, cooler ambient shadows, lower contrast at distance and one focal region.
- Only post accepts bloom (strength,threshold,radius), saturation or contrast (amount), vignette (strength,power), grain (amount,mono) and tint (color,amount). For strict color counts omit extra effects and dithering, keeping contrast and saturation at 1.0.`

/** Learned reusable composition checks (from Phase 4/7 failures + practice). */
export const CRAFT_PLAN_HINTS = Object.freeze([
  'Choose a readable silhouette. Keep a sharp focal boundary and soften secondary edges.',
  'Set the horizon and vanishing points before sizing objects. Use overlap and grounded contact.',
  'Group tones into three or four values. Separate the subject from its background by at least one value.',
  'Follow one key light direction. Align cast shadows, darken contact and limit highlights.',
  'Use narrow highlights on metal and glass, softer textures on wood, cloth and paper.',
  'Keep one focus and 25 to 35 percent quiet space unless full bleed is requested.',
  'Set three to five core colors and a small accent. Balance temperature and value first.',
  'Follow form and light with consistent strokes. Respect low contrast when requested.',
  'Follow explicit palette and count limits even when a style would add decoration.',
])

export const ART_THEORY_HINTS = Object.freeze([
  'Light mixes additively. Pigments mix subtractively. Choose key and ambient colors. Tint lights and shadows locally while retaining local color.',
  'Establish light, midtone and dark groups. Model terminators, bounce light and cast shadows consistent with the source. Darken the contact patch.',
  'Pick a horizon and vanishing points. Shrink and overlap receding forms, cooling and softening them toward the distance. Keep one sharp focus.',
  'Use art only when needed. Respect short prompts without adding unrequested boats, people, birds or ink effects.',
])

/** Round-7.1 small executable contact contract (generic, not object-specific). */
export const CONNECTION_PLAN_HINTS = Object.freeze([
  'Share anchors and overlap attached parts in each group. Use figure joints and IK for people. For specific cross-group contact add connections with a,b,aPart,bPart,maxGap.',
  'Express occlusion through drawing order. Preserve fixed user placements if a contact is impossible.',  'Name both participants and their precise hand, shoulder or joint aliases. Match those parts in the rendered image.',
  'For carrying and holding, define figure hold with object, bounds and hands. Draw the referenced object group after the figure. Never substitute a handshake.',
])

/** Round-5 structural playbook. Reusable construction rules, not subject templates. */
export const STRUCTURE_PLAYBOOK = Object.freeze([
  'Start with mass and contour. Add parts, occlusion, planes of light and material highlights in order.',
  'Use a full figure skeleton from head to ankles. Allow seven to eight heads for adults and about five for children. Match facing throughout, bend elbows and knees via IK, plant feet and project mass over support.',
  'Construct a continuous mountain ridge and subsidiary peaks. Separate light and shade. Cool distant ranges and put mist near the foothills.',
  'Establish one shoreline and waterline anchor for boats and banks. Use mirror_y(y, anchors["waterline"]) for darker rippled reflections. Space waves more tightly in the distance.',
  'Identify objects by silhouette and two to four distinctive parts. Overlap attachments and ground each support with a contact shadow.',
  'Identify the carrier, target and grip first. Use figure hold with a real object identifier. Detached hands, ambiguous labels or overlapping silhouettes cannot establish a grip.',
  'Use local shade and masked fields. Narrow highlights suit reflective surfaces. Soft highlights and subtle texture suit paper, fabric and wood.',
])

/** Prompt-triggered pre-render composition rule: gives the frame air. */
export function quietMarginForPrompt(prompt) {
  const t = String(prompt ?? '')
  if (new RegExp(zh.prompts.fullBleed, 'i').test(t)) return 0
  return new RegExp(zh.prompts.negativeSpace, 'i').test(t) ? 0.085 : 0
}

export const COMPOSITION_SYNTAX_HELP = 'Optional layout: append @{object|center=0.50,0.45|width=0.28|rotation=12|skew=6|focus=primary}. Position and width are canvas fractions. Rotation and horizontal skew are in degrees. Focus accepts primary, secondary or background.'

/** Strict number for the deterministic syntax: no parseFloat prefix acceptance. */
function _compositionNumber(value, { percent = false, degrees = false } = {}) {
  let s = String(value ?? '').trim()
  let isPercent = false
  if (percent && s.endsWith('%')) { isPercent = true; s = s.slice(0, -1).trim() }
  if (degrees) s = s.replace(/(?:°|deg)$/i, '').trim()
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(s)) return NaN
  const n = Number(s)
  if (!Number.isFinite(n)) return NaN
  return isPercent ? n / 100 : n
}

/** Deterministic parser for the optional @{name|key=value|...} syntax.
 * It never confuses rotation with skew: both are parsed separately (degrees). */
export function parseCompositionDirectives(text) {
  const source = String(text ?? '')
  if (/@\{\s*\}/.test(source)) throw new GenesisError('A composition directive cannot be empty.', 'BAD_COMPOSITION')
  const blocks = [...source.matchAll(/@\{([^{}]+)\}/g)]
  if (blocks.length === 0) return { prompt: source, directives: [] }
  const seen = new Set(); const directives = []
  for (const block of blocks) {
    const parts = block[1].split(new RegExp(zh.punctuation.fields)).map((v) => v.trim()).filter(Boolean)
    const name = parts.shift()
    if (!name) throw new GenesisError('A composition directive needs an object name.', 'BAD_COMPOSITION')
    if (seen.has(name)) throw new GenesisError(`Duplicate composition target ${name}.`, 'BAD_COMPOSITION')
    seen.add(name)
    const d = { name }
    for (const part of parts) {
      let key, value
      const kv = part.match(new RegExp(zh.punctuation.pair))
      if (kv) { key = kv[1].trim(); value = kv[2].trim() } else {
        const kw = part.match(/^(\S+)\s+(.+)$/); if (kw) { key = kw[1].trim(); value = kw[2].trim() } else { key = part.trim(); value = '' }
      }
      const norm = key.toLowerCase().replace(/\s+/g, '')
      if (zh.prompts.center.includes(norm)) {
        const v = value.replace(new RegExp(zh.punctuation.parentheses, 'g'), '').split(new RegExp(zh.punctuation.coordinates)).map((x) => _compositionNumber(x))
        if (v.length !== 2 || !v.every((x) => Number.isFinite(x) && x >= 0 && x <= 1)) throw new GenesisError(`${name} needs a center with two coordinates from 0 to 1.`, 'BAD_COMPOSITION')
        d.center = v
      } else if (norm === 'x' || norm === 'cx') { const v = _compositionNumber(value); if (!Number.isFinite(v) || v < 0 || v > 1) throw new GenesisError('${name} needs an x coordinate between 0 and 1.', 'BAD_COMPOSITION'); d._x = v }
      else if (norm === 'y' || norm === 'cy') { const v = _compositionNumber(value); if (!Number.isFinite(v) || v < 0 || v > 1) throw new GenesisError('${name} needs a y coordinate between 0 and 1.', 'BAD_COMPOSITION'); d._y = v }
      else if (zh.prompts.width.includes(norm)) {
        const v = _compositionNumber(value, { percent: true })
        if (!Number.isFinite(v) || v <= 0 || v > 2) throw new GenesisError(`${name} needs a width greater than 0 and at most 2, or a percentage.`, 'BAD_COMPOSITION')
        d.width = v
      } else if (zh.prompts.rotate.includes(norm)) {
        const v = _compositionNumber(value, { degrees: true }); if (!Number.isFinite(v) || Math.abs(v) > 3600) throw new GenesisError('${name} needs a rotation within 360 degrees.', 'BAD_COMPOSITION'); d.rotation = v
      } else if (zh.prompts.skew.includes(norm)) {
        const v = _compositionNumber(value, { degrees: true }); if (!Number.isFinite(v) || Math.abs(v) > 60) throw new GenesisError('${name} needs a skew within 60 degrees.', 'BAD_COMPOSITION'); d.skew = v
      } else if (zh.prompts.focus.includes(norm)) {
        const p = value.toLowerCase()
        d.priority = zh.prompts.primary.includes(p) ? 'primary' : zh.prompts.secondary.includes(p) ? 'secondary' : zh.prompts.background.includes(p) ? 'background' : null
        if (d.priority === null) throw new GenesisError(`${name} needs a primary, secondary or background focus.`, 'BAD_COMPOSITION')
      } else throw new GenesisError(`Unknown composition field ${JSON.stringify(key)} for ${name}.`, 'BAD_COMPOSITION')
    }
    if (d._x !== undefined || d._y !== undefined) {
      if (d.center === undefined) d.center = [.5, .5]
      if (d._x !== undefined) d.center[0] = d._x; if (d._y !== undefined) d.center[1] = d._y
      delete d._x; delete d._y
    }
    directives.push(d)
  }
  const prompt = source.replace(/@\{[^{}]+\}/g, ' ').replace(/\s+/g, ' ').trim()
  if (prompt === '') throw new GenesisError('Enter a scene description alongside the composition directives.', 'EMPTY_PROMPT')
  return { prompt, directives }
}

/** Apply parsed directives to same-named groups. Only explicitly given fields
 * are overwritten; unspecified centre/width/rotation/skew/priority survive.
 * Idempotent: target fields are assigned, never accumulated. */
export function applyCompositionDirectives(spec, directives) {
  if (!Array.isArray(directives) || directives.length === 0) return { applied: 0, missing: [], targets: [] }
  const byName = new Map()
  for (const layer of Array.isArray(spec?.layers) ? spec.layers : []) {
    if (isPlainObject(layer) && layer.type === 'group') {
      const nm = String(layer.name ?? layer.id ?? '')
      if (nm !== '') byName.set(nm, layer)
    }
  }
  const missing = []
  for (const d of directives) {
    const g = byName.get(String(d.name))
    if (!g) { missing.push(d.name); continue }
    const target = isPlainObject(g.target) ? { ...g.target } : {}
    if (d.center !== undefined) target.center = [d.center[0], d.center[1]]
    if (d.width !== undefined) target.width = d.width
    if (d.rotation !== undefined) target.rotation = d.rotation
    if (d.skew !== undefined) target.skew = d.skew
    if (d.priority !== undefined) target.priority = d.priority
    g.target = target
  }
  if (missing.length > 0) throw new GenesisError(`Missing groups for composition targets ${missing.join(', ')}.`, 'COMPOSITION_TARGET_MISSING')
  spec.compositionDirectives = directives.map((d) => ({ ...d }))
  return { applied: directives.length, missing: [], targets: directives.map((d) => d.name) }
}


export const PLAN_STRUCTURE_VERSION = 'r10.2-figure-contact'

/** General obligation detector for people/part contact. Not a subject template:
 * it only tells the planner which structural primitives the language requires.
 * Remove negated people first so pure landscape prompts retain their route. */
export function analyzeHumanPlanRequirements(prompt) {
  const raw = String(prompt ?? '')
  let text = raw.replace(new RegExp(zh.prompts.empty, 'gu'), ' ')
  text = text.replace(new RegExp(zh.prompts.remote, 'gu'), ' ')
  let en = raw.toLowerCase().replace(/\b(?:no|without|not any)\s+(?:any\s+)?(?:people|person|humans?|human beings?|figures?|characters?)\b/g, ' ').replace(/\bno one\b/g, ' ')
  const nouns = zh.prompts.people
  const zhNum = zh.prompts.number
  function parseNum(v) {
  const unit = zh.prompts.units
    if (/^\d+$/.test(v)) return Number(v)
    if (zh.prompts.several.includes(v)) return 2
    if (v.length === 1 && zh.prompts.digits[v]) return zh.prompts.digits[v]
    let total=0, section=0, num=0
    for (const ch of v) { if (Object.hasOwn(zh.prompts.digits, ch)) num = zh.prompts.digits[ch]
      else if (unit[ch]) { section += (num || 1) * unit[ch]; if (unit[ch] >= 10000) { total += section; section = 0 } num = 0 }
    }
    return total + section + num
  }
  const humanMatches = []
  let count = 0
  const direct = new RegExp('(' + zhNum + zh.prompts.counter + nouns + ')', 'gu')
  for (const m of text.matchAll(direct)) { humanMatches.push(m[0].trim()); count += parseNum(m[1]) }
  const modified = new RegExp('(' + zhNum + zh.prompts.description + nouns + ')', 'gu')
  for (const m of text.matchAll(modified)) { if (!humanMatches.includes(m[0].trim())) humanMatches.push(m[0].trim()); count += parseNum(m[1]) }
  const nounOnly = new RegExp('(?:' + nouns + zh.prompts.somebody, 'u')
  if (nounOnly.test(text)) { const m = text.match(nounOnly); if (m) humanMatches.push(m[0]) }
  const bareRe = new RegExp(zh.prompts.barePerson, 'gu')
  for (const m of text.matchAll(bareRe)) humanMatches.push(m[0])
  const enHuman = /\b(?:people|persons?|human(?:s)?|man|men|woman|women|girls?|boys?|children|child|kids?|friends?|couples?|travell?ers?|walkers?|hikers?|dancers?|artists?|workers?|players?|students?|teachers?|visitors?|passengers?|someone|somebody|villagers?|citizens?)\b/gi
  for (const m of en.matchAll(enHuman)) humanMatches.push(m[0])
  const enNums = { one:1, two:2, three:3, four:4, five:5, six:6, seven:7, eight:8, nine:9, ten:10, several:2, many:3, a:1, an:1 }
  const enNumRe = /\b(one|two|three|four|five|six|seven|eight|nine|ten|several|many|a|an|\d+)\s+(?:(?:young|old|little|tall|short|quiet|lone|traveling|travelling|standing|walking|nearby|other)\s+){0,3}(?:people|persons?|humans?|men|women|girls?|boys?|children|friends?|travell?ers?|dancers?|artists?|workers?|players?|students?|teachers?|visitors?|passengers?)\b/gi
  for (const m of en.matchAll(enNumRe)) count += (Number.isFinite(Number(m[1])) ? Number(m[1]) : (enNums[m[1].toLowerCase()] ?? 1))
  const evidence = [...new Set(humanMatches.filter(Boolean))].slice(0, 6)
  let requiresFigure = evidence.length > 0
  if (requiresFigure && new RegExp(zh.prompts.pair).test(raw)) count = Math.max(count, 2)

  // Generic object-support obligation: a person carries/holds an inanimate object.
  // This is distinct from human-to-human part contact (handshake, hug, shoulder touch).
  const objectHeads = [...zh.prompts.objectHeads].sort((a,b)=>b.length-a.length)
  const zhObjAlt = objectHeads.join('|')
  const zhSupportRe = new RegExp(zh.prompts.carrier + zhObjAlt + ')', 'gu')
  const negSupportZh = new RegExp(zh.prompts.noSupport, 'u')
  const zhCarrierRe = new RegExp('(' + zhNum + zh.prompts.carrierCount, 'u')
  const clauseBefore = (s, idx) => s.slice(0, idx).split(new RegExp(zh.punctuation.clause)).pop()
  const holds = []
  for (const m of raw.matchAll(zhSupportRe)) {
    const pre = raw.slice(Math.max(0, m.index - 24), m.index)
    if (negSupportZh.test(pre)) continue
    const cp = clauseBefore(raw, m.index)
    let handCount = null
    if (new RegExp(zh.prompts.bothHands).test(cp)) handCount = 2
    else if (new RegExp(zh.prompts.singleHand).test(cp)) handCount = 1
    let carriers = 1
    const cm = cp.match(zhCarrierRe)
    if (cm) carriers = parseNum(cm[1]) || 1
    holds.push({ verb: m[1], target: m[2], handCount, carriers: Math.max(1, Math.min(12, carriers)), index: m.index, text: m[0] })
  }
  const enObjectAlt = '(boxes|box|crates|crate|baskets|basket|packages|package|parcels?|bags?|backpacks?|suitcases?|luggage|buckets?|pots?|books?|chairs?|tables?|tools?|equipment|goods|cargo|load|objects?|items?)'
  const enSupportRe = new RegExp('\\b(carry|carries|carrying|carried|hold|holds|holding|held|lift|lifts|lifting|lifted|support|supports|supporting|supported|bring|brings|bringing|brought)\\s+(?:(?:a|an|the|one|two|three|some|his|her|their|both|single)\\s+){0,3}' + enObjectAlt + '\\b', 'gi')
  const negSupportEn = /\b(?:not|never|without|no longer|doesn't|does not|don't|do not|isn't|is not|aren't|are not|avoid(?:s|ing)?|prevent(?:s|ing)?)\b(?:\s+\w+){0,2}\s*$/i
  const rawLower = raw.toLowerCase()
  for (const m of rawLower.matchAll(enSupportRe)) {
    if (negSupportEn.test(rawLower.slice(Math.max(0, m.index - 32), m.index))) continue
    const cp = rawLower.slice(0, m.index).split(/[.!?;,\n]/).pop()
    let handCount = null
    if (/\b(?:both hands|two hands|with both hands)\b/.test(cp)) handCount = 2
    else if (/\b(?:one hand|single hand|with one hand)\b/.test(cp)) handCount = 1
    let carriers = 1
    const cm = cp.match(/\b(one|two|three|four|five|six|seven|eight|nine|ten|several|many|\d+)\s+(?:people|persons?|humans?|men|women|children|friends?|workers?|artists?|students?|players?|passengers?)\b/gi)
    if (cm && cm.length) { const q = cm[cm.length - 1].match(/\b(one|two|three|four|five|six|seven|eight|nine|ten|several|many|\d+)\b/); if (q) carriers = Number.isFinite(Number(q[1])) ? Number(q[1]) : (enNums[q[1].toLowerCase()] ?? 1) }
    holds.push({ verb: m[1].toLowerCase(), target: m[2].toLowerCase(), handCount, carriers: Math.max(1, Math.min(12, carriers)), index: m.index, text: m[0] })
  }
  const requiresHold = holds.length > 0
  if (requiresHold) requiresFigure = true
  const minHoldFigures = requiresHold ? Math.min(12, Math.max(1, holds.length > 1 ? holds.reduce((a, h) => a + h.carriers, 0) : holds[0].carriers)) : 0
  const holdHandCounts = [...new Set(holds.map(h => h.handCount).filter(v => v !== null))]
  const holdHandCount = holdHandCounts.length === 1 ? holdHandCounts[0] : null
  const holdTargets = [...new Set(holds.map(h => h.target))]
  const holdPhrases = [...new Set(holds.map(h => h.text))].slice(0, 6)
  const contactText = text.replace(new RegExp(zhSupportRe.source, 'gu'), ' ')
  const contactEnText = en.replace(new RegExp(enSupportRe.source, 'gi'), ' ')

  const contactZh = new RegExp(zh.prompts.contact, 'g')
  const negZhBefore = new RegExp(zh.prompts.negated, 'u')
  const contactMatches = []
  for (const m of contactText.matchAll(contactZh)) { const pre = contactText.slice(Math.max(0, m.index - 14), m.index); if (!negZhBefore.test(pre)) contactMatches.push(m[0]) }
  const contactEn = /\b(?:touch(?:es|ed|ing)?|contact(?:s|ed|ing)?|against|holding hands?|hand[- ]in[- ]hand|hands? (?:touch|meet)|arms? around|hug(?:s|ged|ging)?|embrac(?:e|es|ed|ing)|back[- ]to[- ]back|shoulder[- ]to[- ]shoulder|shoulders? (?:touch|meet)|leaning (?:on|against)|lean(?:s|ing)?|resting (?:on|against)|rest(?:s|ing)? (?:on|against)|linked arms?|arm in arm|kiss(?:es|ed|ing)?|handshake|holding|holds?|holding a|carrying|carries)\b/gi
  const negEnBefore = /\b(?:no|not|never|without|don'?t|doesn'?t|do not|does not|avoid(?:s|ing)?|prevent(?:s|ing)?)\s+(?:\w+\s+){0,2}$/i
  for (const m of contactEnText.matchAll(contactEn)) { const pre = contactEnText.slice(Math.max(0, m.index - 28), m.index); if (!negEnBefore.test(pre)) contactMatches.push(m[0]) }
  const partDefs = [
    {id:'shoulder', re:new RegExp(zh.prompts.shoulder, 'i'), parts:['shoulder_l','shoulder_r']},
    {id:'hand', re:new RegExp(zh.prompts.hand, 'i'), parts:['hand_l','hand_r','wrist_l','wrist_r']},
    {id:'arm', re:new RegExp(zh.prompts.arm, 'i'), parts:['upper_arm_l','upper_arm_r','forearm_l','forearm_r','elbow_l','elbow_r']},
    {id:'back', re:new RegExp(zh.prompts.back, 'i'), parts:['chest','pelvis']},
    {id:'chest', re:new RegExp(zh.prompts.chest, 'i'), parts:['chest']},
    {id:'head', re:new RegExp(zh.prompts.head, 'i'), parts:['head']},
    {id:'waist', re:new RegExp(zh.prompts.waist, 'i'), parts:['pelvis','hip_l','hip_r']},
    {id:'knee', re:new RegExp(zh.prompts.knee, 'i'), parts:['knee_l','knee_r']},
    {id:'foot', re:new RegExp(zh.prompts.foot, 'i'), parts:['ankle_l','ankle_r','foot_l','foot_r']},
    {id:'elbow', re:new RegExp(zh.prompts.elbow, 'i'), parts:['elbow_l','elbow_r']},
  ]
  const cats = partDefs.filter(d => d.re.test(contactText) || d.re.test(contactEnText)).map(d => d.id)
  if (new RegExp(zh.prompts.hug, 'i').test(contactText + ' ' + contactEnText) && !cats.includes('arm')) cats.push('arm')
  if (new RegExp(zh.prompts.handshake, 'i').test(contactText + ' ' + contactEnText) && !cats.includes('hand')) cats.push('hand')
  if (new RegExp(zh.prompts.backToBack, 'i').test(contactText + ' ' + contactEnText) && !cats.includes('back')) cats.push('back')
  if (/shoulder[- ]to[- ]shoulder/i.test(contactText + ' ' + contactEnText) && !cats.includes('shoulder')) cats.push('shoulder')
  const requiresPartContact = contactMatches.length > 0 && requiresFigure && cats.length > 0
  const contactParts = requiresPartContact ? [...new Set(cats)] : []
  const countCap = 12
  const capCount = Math.min(countCap, count || 1)
  return { version: PLAN_STRUCTURE_VERSION, requiresFigure, minFigures: requiresFigure ? capCount : 0,
    requiresPartContact, contactParts,
    requiresHold, minHoldFigures, holdHandCount, holdHandCounts, holdTargets, holdPhrases,
    holds: holds.map(h => ({ verb: h.verb, target: h.target, handCount: h.handCount, carriers: h.carriers })),
    contactPartOptions: Object.fromEntries(partDefs.filter(d => contactParts.includes(d.id)).map(d => [d.id, d.parts])),
    evidence, contactEvidence: [...new Set(contactMatches)].slice(0, 4), countCapped: count > countCap }
}

function humanContractText(prompt) {
  const r = analyzeHumanPlanRequirements(prompt)
  if (!r.requiresFigure) return ''
  const lines = []
  lines.push(`- Use at least ${r.minFigures} articulated type:"figure" layers for ${r.evidence.join(', ') || 'the requested people'}. Never assemble people out of SDF primitives.`)
  if (r.requiresPartContact) {
    const opts = r.contactParts.map(c => c + ' -> ' + (r.contactPartOptions[c] || []).join('/')).join(', ')
    lines.push(`- For ${r.contactEvidence.join(', ') || 'physical contact'}, use top-level connections with a,b,aPart,bPart. Bring the actual joint masks together via IK. Allowed parts include ${opts}.`)
  }
  if (r.requiresHold) {
    lines.push(`- For ${r.holdPhrases?.join(', ') || 'carrying'}, use figure hold with the real object group id, bounds and hands. Draw that group after its carrier. Do not substitute connections or a handshake.`)
    if (r.holdHandCount === 2) lines.push('- Both l and r are required in hold.hands.')
    else if (r.holdHandCount === 1) lines.push('- Include exactly one hand in hold.hands.')
    else if ((r.holdHandCounts || []).length > 1) lines.push('- Follow the requested number of hands for each separate action.')
    lines.push(`- At least ${r.minHoldFigures} figures need hold. Validate the target, its visibility, layer order, hand count and final rendered support.`)
  }
  lines.push('- These are mandatory. The service checks the structure and actual contact without automatic retries or invented skeletons.')
  return lines.join('\n')
}

export function buildPlanUserMessage({ prompt, width, height, seed, supersample, presetHint, style = 'none', compositionDirectives = [] }) {
  const hint = presetHint
    ? `\nReference for inspiration only: ${presetHint}`
    : ''
  const styleHint = STYLE_GUIDANCE[style] ?? STYLE_GUIDANCE.none
  const craft = CRAFT_PLAN_HINTS.map((line) => `- ${line}`).join('\n')
  const structure = STRUCTURE_PLAYBOOK.map((line) => `- ${line}`).join('\n')
  const connections = CONNECTION_PLAN_HINTS.map((line) => `- ${line}`).join('\n')
  const art = ART_THEORY_HINTS.map((line) => `- ${line}`).join('\n')
  const nineLesson = NINE_LESSON_HINTS.map((line) => `- ${line}`).join('\n')
  const scene = SCENE_LANGUAGE_HINTS.map((line) => `- ${line}`).join('\n')
  const directives = Array.isArray(compositionDirectives) && compositionDirectives.length
    ? `\nCreate one complete group per exact target name. The service applies each target once.\n${compositionDirectives.map((d) => `- ${JSON.stringify(d)}`).join('\n')}\n`
    : ''
  return `User description
"""
${prompt}
"""
${hint}
${humanContractText(prompt) ? 'Required structure\n' + humanContractText(prompt) + '\n' : ''}Selected style: ${style} (${styleHint})
Design shapes, values, edges, negative space and light for this style while retaining the requested subjects.
Scene design
${scene}
${directives}
Composition checks
${craft}
Lighting and space
${art}
Art fundamentals
${nineLesson}
Construction before detail
${structure}
Explicit contact and occlusion
${connections}
Return only GVL 1.1 JSON. Canvas ${width}×${height}, seed ${seed}, canvas.supersample ${supersample}.`
}

export function planSummary({ finishKind, usage, seconds }) {
  return {
    finishKind: finishKind ?? 'stop',
    ...(usage ? { usage } : {}),
    seconds: Math.round(seconds * 1000) / 1000,
  }
}

/** Render a small human label for a GVL record / version. */
export function gvlLabel(spec) {
  if (!isPlainObject(spec)) return 'GVL'
  if (typeof spec.name === 'string' && spec.name.trim() !== '') return spec.name.trim()
  if (typeof spec.description === 'string' && spec.description.trim() !== '') return spec.description.trim().slice(0, 60)
  return 'GVL'
}
