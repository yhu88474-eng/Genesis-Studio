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
  { id: 'none', labelZh: '原样', labelEn: 'Original' },
  { id: 'woodcut', labelZh: '套色木刻', labelEn: 'Woodcut' },
  { id: 'ink', labelZh: '水墨留白', labelEn: 'Ink wash' },
  { id: 'papercut', labelZh: '剪纸叠层', labelEn: 'Papercut' },
  { id: 'pixel', labelZh: '像素画', labelEn: 'Pixel art' },
  { id: 'scifi', labelZh: '科幻概念', labelEn: 'Sci-fi concept' },
  { id: 'abstract', labelZh: '抽象构成', labelEn: 'Abstract composition' },
  { id: 'watercolor', labelZh: '水彩', labelEn: 'Watercolor' },
  { id: 'oil', labelZh: '厚涂油画', labelEn: 'Impasto oil' },
  { id: 'cel', labelZh: '漫画赛璐璐', labelEn: 'Cel comic' },
  { id: 'minimal', labelZh: '极简平面', labelEn: 'Minimal flat' },
])
export const RENDER_STYLE_IDS = RENDER_STYLES.map((entry) => entry.id)
export const POST_LAYER_TYPES = Object.freeze(['bloom', 'saturation', 'contrast', 'vignette', 'grain', 'tint'])
// R14 creation paths. 2D painting is the default for NEW plans only; old GVLs
// without a creationMode are never rewritten.
export const CREATION_MODES = Object.freeze([
  { id: 'paint2d', labelZh: '二维绘画', labelEn: '2D painting' },
  { id: 'assist3d', labelZh: '三维辅助绘画', labelEn: '3D-assisted 2D painting' },
  { id: 'render3d', labelZh: '三维渲染（角色3D，背景二维）', labelEn: '3D render (3D figures, 2D backdrop)' },
])
export const CREATION_MODE_IDS = CREATION_MODES.map((x) => x.id)

export function normalizeCreationMode(value, fallback = 'paint2d') {
  if (value === undefined || value === null || value === '') return fallback
  const v = String(value).trim().toLowerCase()
  if (!CREATION_MODE_IDS.includes(v)) throw new GenesisError(`未知创作模式 ${JSON.stringify(value)}；可用：${CREATION_MODE_IDS.join(', ')}。`, 'BAD_CREATION_MODE')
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
  none: '保留描述中的自然题材。优先清楚的主体→中景→背景层次与可信的光照。',
  woodcut: '规划成 3–4 个明度块和强剪影，细节可少；留大块纸白，避免依赖细腻渐变。',
  ink: '经营留白、墨色浓淡、疏密与虚实；少画细节，给雾气/空白留位置。',
  papercut: '用少而清楚的平面形状和层叠关系，背景简洁，边缘要完整可剪。',
  pixel: '形体尽量概括成块，边缘沿大色块，避免细小纹理。',
  scifi: '科幻概念要从规划时设计整幅场景：主物、次物、环境都用统一的机械语汇（分段硬壳、倒角边、嵌入缝、局部功能件/传感/轮毂）；低亮环境、受控的局部发光和邻面反射、接触阴影与前后景深度。不要全局蓝滤镜、满屏噪点、星点或固定装饰。日用品也可机械化。',
  abstract: '抽象构成：保留主体的形状/色彩记忆，但重组为大块几何、错位与负形；不追求写实细节，避免空泛随机。',
  watercolor: '水彩：轻透水洗、柔边留白与少量较深湿边；形体简化，避免密密麻麻的细节和纯平涂。',
  oil: '厚涂油画：明确亮暗色块、饱和但不刺眼，笔触方向一致有厚度，允许可见颜料肌理。',
  cel: '漫画赛璐璐：清楚外轮廓、少量平涂色阶和干净剪影；少用渐变与噪点，形体可夸张。',
  minimal: '极简平面：3–4 个平色、超大留白、一个强几何焦点；去掉纹理与无关小物。',
})

/** Whole-scene style design: main, secondary and environment share one language. */
export const SCENE_LANGUAGE_HINTS = Object.freeze([
  '先定整幅场景的设计语言：主物的轮廓/部件、次物的比例、环境的地面/结构/远景，都要用同一风格语汇；不能只给主体换材质而让环境照旧。',
  '设计顺序：主物 → 次物 → 环境 → 材质/分段/功能件 → 单一主光 + 局部辅光 → 接触阴影/前后景。光只落在该落的地方。',
  '每幅构图由题材与叙事决定：不要每张用同一套布局；用 group 的 target/center 明确主次，环境退后，主体保留身份和用户颜色。',
])


export function normalizeRenderStyle(value, fallback = 'none') {
  if (value === undefined || value === null || value === '') return fallback
  if (typeof value !== 'string' || !RENDER_STYLE_IDS.includes(value)) {
    throw new GenesisError(`未知画风 ${JSON.stringify(value)}；可用：${RENDER_STYLE_IDS.join(', ')}。`, 'BAD_STYLE')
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
  const negative = /(?:不要|不画|别画|别要|没有|无|去掉|去除|不是)\s*(?:画|一座|一幅|一张|片|个)?\s*(?:山水|山|峰|岭|峡|谷|崖|江|河|湖|溪|泉|瀑|松|云雾|云海|雪|夜色|月色|风景|景色|森林|树林|树|林|草原|沙漠|沙丘|戈壁|丘陵|原野|田野|草甸|海面|海岸|海水|海)/gu
  let withoutPeople = text.replace(negative, '').replace(/(?:没有|无人|无|不见|空无|绝无|毫无|不留)\s*(?:人|人物|人影|游人|行人|人烟|船只?|舟|帆|飞鸟|鸟)(?:影)?/gu, '')
  withoutPeople = withoutPeople.replace(/人迹罕至|空无一人|杳无人烟|荒无人烟|不见人烟/gu, '')
  // A polite generation wrapper is not a subject: "生成一张海边的夕阳" and
  // "海边的夕阳" must take the same scope decision. Strip only leading command
  // boilerplate; substantive subject/style words are untouched.
  withoutPeople = withoutPeople.replace(/^(?:(?:请|请帮|麻烦|帮我|帮忙|给我|为我|我想|我要|能不能|可以)[\s，,]*)*(?:生成|绘制|描绘|创作|画|做|来|出|拍)(?:[\s，,]*)(?:(?:一张|一幅|一个|一片|张|幅|个|张图|一幅画|一张图))?/u, '')
  const cleaned = withoutPeople.replace(/[\s，。,.!?！？、；;：:"“”'‘’()（）【】\[\]—–\-]/g, '')
  if (cleaned === '') return false
  const words = [
    // terrain / water / vegetation / atmospheric natural scene terms
    '生成','绘制','描绘','创作','帮我','帮我画','请帮我','请画','请生成','给我','麻烦了','一张','一幅','一个','一片','一幅画','一张图','张图',
    '山水','山脉','山峰','山峦','山顶','山脊','山谷','山坡','山间','群山','峰顶','悬崖','峭壁','峡谷','河谷','河流','河水','湖水','湖面','湖泊','池水','池塘','溪流','溪水','瀑布','泉水','海岸','海面','海边','海上','海浪','海水','海风','海岸线','海','沙滩','海滨',
    '森林','树林','树丛','草地','草甸','草原','原野','田野','田地','麦田','麦穗','麦浪','麦芒','麦秆','稻穗','稻田','谷穗','稻草','田埂','摇曳','金色','沙漠','沙丘','戈壁','丘陵','高原','平原','冰川','雪原','雪山','雪峰','云海','云层','云彩','云雾','烟雨','雨雾','晨雾','雾气','薄雾','雨丝','细雨','小雨','暴雨','雨','雪','冰','霜','露','霞光','晚霞','朝霞','朝阳','夕阳','落日','日落','日出','月光','月色','星光','星空','天空','夜色','夜景','星夜','月夜','晴空','云','风','雾','山','峰','岭','峦','峡','谷','崖','江','河','湖','溪','川','泉','瀑','松','林','树','草原','原野','海','天',
    // common grammatical / scope fillers (no subject nouns)
    '的','和','与','及','在','中','里','内','上','下','中','间','之','有','是','着','了','被','为','一片','一座','一条','一道','一幅','一汪','一轮','一抹','层层','层层叠叠','交相','相连','绵延','起伏','连绵','辽阔','广阔','无边','苍茫','宁静','安静','寂静','壮丽','壮阔','美丽','遥远','远处','远山','近处','近景','前景','背景','薄薄','厚厚','轻轻','慢慢','缓缓','微微','淡淡','浓','深','浅','高','低','大','小','多','少','蓝','蓝蓝','金','金黄','红','红红','绿','绿绿','白','白白','灰','紫色','粉色','橙色','黄色','青色','碧绿','翠绿','银白','清','清澈','明','明亮','暗','昏暗','暖','冷','凉','柔和','静静','静','悠悠','悠悠然','层叠','错落','交错','成片','成林','环抱','围绕','倒映','倒影','映照','照耀','洒满','洒落','笼罩','弥漫','飘荡','飘落','纷飞','飞舞','闪耀','闪烁','铺满','铺展','伸展','延伸到','尽头','地平线','天际','天边','远处','远方','前面','后面','四周','周围','上方','下方','当中','其中','之间','之上','之下',
    // time light / weather modifiers (not anchors by themselves)
    '清晨','早晨','朝霞','晨曦','破晓','早晨','黎明','白昼','白天','正午','中午','午后','下午','黄昏','傍晚','薄暮','暮色','夕暮','入夜','深夜','午夜','夜间','夜晚','月夜','星夜','夜色','晴','晴朗','阴天','阴云','多云','雨夜','雨雾','雪白','飘雪','大雪','积雪','雪后','雨中','雨后','风起','微风','轻风','薄雾','浓雾','晨雾','云雾',
    // pure-scene modifiers / style words accepted only when the rest is scene vocabulary
    '景深','大景深','深景深','浅景深','背景虚化','虚化背景','背景柔和','全景清晰','虚化','前景清晰','背景清晰','画','幅','张','片','面','座','条','道','轮','抹','层','丛','群','只','个','只只','点点','点点星光','交相辉映','覆盖','覆盖着','覆盖了','并','并且','处于','状态','时','时分','一叶','一叶扁舟','晨光','低光','微光','轻拂','清风','吹拂','吹过','泛起','泛着','映出','呈现','显出','显得','巍然','挺立','伫立','高耸','直插','接天','苍翠','葱郁','寂静','静谧','幽静','清澈','湛蓝','碧蓝','洁白','银白','泛白','闪亮','晶莹','浩渺','浩荡','汹涌','粼粼','层林尽染','舟','帆','船','小舟','扁舟','渔船','渔舟','帆影','湖边','湖畔','湖岸','湖心','河岸','河畔','溪边','溪畔','泉边','瀑下','岸边','水边','山脚','山腰','山顶','山巅','山麓','林间','林边','林缘','旷野','旷野上','湿地','沼泽','平静','从','向','往','至','由','自','落下','落','流过','流向','流入','奔流','倾泻','飞泻','垂落','挂下','从天而降','蜿蜒','盘旋','延伸','通向','汇入','穿过','越过','绕过','沿着','顺着'
  ].sort((a,b)=>b.length-a.length)
  let ok=[true]; // dp prefix segmentation
  for(let i=0;i<cleaned.length;i++) ok[i+1]=false
  for(let i=0;i<cleaned.length;i++) if(ok[i]) for(const w of words) if(cleaned.startsWith(w,i)) ok[i+w.length]=true
  if(!ok[cleaned.length]) return false
  // anchor required (all anchors are natural scene terms; not time alone)
  const anchors=/山水|山|峰|岭|峡|谷|崖|江|河|湖|溪|泉|瀑|海|森林|树林|林|草原|原野|田野|麦田|麦穗|麦浪|麦|草甸|沙漠|沙丘|戈壁|丘陵|高原|平原|冰川|雪原|雪山|云海|云雾|雨雾|烟雨|晨雾|夜色|夜景|星夜|月夜|月光|月色|星光|天空|云霞|晚霞|朝霞|朝阳|夕阳|落日|日出|雪|雨|雾|云|松|舟|帆|船/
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
  text = text.replace(/(?:不要|不画|别画|别要|没有|无|去掉|去除)\s*(?:画|一座|一幅|一张|片|个)?\s*(?:山水|山|峰|岭|峡|谷|崖|江|河|湖|溪|泉|瀑|松|云雾|云海|雪|夜色|月色|风景|景色)/gu, '')
  if (/科幻|赛博|未来|机甲|水彩|油画|厚涂|赛璐璐|漫画|动漫|极简|抽象|波普|拼贴|招贴|海报|产品图|概念图/.test(text)) return false
  const landscape = /山水|山|峰|岭|峡|谷|崖|江|河|湖|溪|泉|瀑|云海|云雾|雨雾|雨夜|烟雨|晨雾|夜色|月色|夜景|日出|日落|落日|雪|松|舟|帆|风景|景色/.test(text)
  const nonLandscape = /城市|街道|街角|楼|店|车|室内|房间|人物|女孩|男孩|少女|少年|儿童|老人|猫|狗|动物|松鼠|松果|松露|松茸|山羊|火山|雪花|雪人|雪糕|雪橇|图标|logo|标志|贴纸|徽章|海报|标题|文字|手表|腕表|玻璃杯|咖啡|茶具|建筑|桥|灯塔|机器人|机甲|宇航员|飞船|太空|星球|空间站|相机|照片|肖像|花束|书籍/.test(text)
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
    name: '风景 · 光色与地貌',
    description: `短提示直出：${String(prompt).trim().slice(0, 80)}`,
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
  const message = error instanceof Error ? error.message : String(error ?? '未知错误')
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
    throw new GenesisError(`${name} 必须是整数。`, 'BAD_SETTINGS')
  }
  return value
}

/** Validate UI controls. Missing fields fall back to `base` or DEFAULTS. */
export function normalizeSettings(input = {}, base = DEFAULTS) {
  const seed = toInteger(input.seed ?? base.seed, 'seed')
  const width = toInteger(input.width ?? base.width, '宽度')
  const height = toInteger(input.height ?? base.height, '高度')
  const supersample = toInteger(input.supersample ?? base.supersample, 'supersample')
  if (seed < 0 || seed > 2147483647) throw new GenesisError('seed 必须在 0–2147483647 之间。', 'BAD_SETTINGS')
  for (const [label, side] of [['宽度', width], ['高度', height]]) {
    if (side < MIN_SIDE || side > MAX_SIDE) {
      throw new GenesisError(`${label}必须在 ${MIN_SIDE}–${MAX_SIDE} 像素之间。`, 'BAD_SETTINGS')
    }
  }
  if (supersample !== 1 && supersample !== 2) throw new GenesisError('supersample（质量）只能是 1 或 2。', 'BAD_SETTINGS')
  return { seed, width, height, supersample }
}

export function normalizePrompt(value) {
  if (typeof value !== 'string') throw new GenesisError('请填写画面描述（prompt）。', 'BAD_REQUEST')
  const prompt = value.trim()
  if (prompt === '') throw new GenesisError('画面描述不能为空。', 'BAD_REQUEST')
  if (prompt.length > MAX_PROMPT_CHARS) {
    throw new GenesisError(`画面描述过长（${prompt.length} 字符，最多 ${MAX_PROMPT_CHARS}）。`, 'BAD_REQUEST')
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
      throw new GenesisError(`GVL 不是合法的 JSON：${error.message}`, 'BAD_GVL')
    }
  }
  if (!isPlainObject(spec)) throw new GenesisError('GVL 必须是一个 JSON 对象。', 'BAD_GVL')
  spec = cloneJson(spec)

  if (typeof spec.gvl !== 'string' || !/^1\./.test(spec.gvl)) {
    throw new GenesisError('GVL 顶层必须有 "gvl": "1.0"，且版本必须是 1.x。', 'BAD_GVL')
  }
  if (!isPlainObject(spec.canvas)) throw new GenesisError('GVL 必须包含 canvas 对象（width/height/background/supersample）。', 'BAD_GVL')
  if (spec.canvas.background !== undefined && typeof spec.canvas.background !== 'string' && !Array.isArray(spec.canvas.background)) {
    throw new GenesisError('canvas.background 必须是颜色字符串或颜色数组。', 'BAD_GVL')
  }
  const designWidth = spec.canvas.width ?? DEFAULTS.width
  const designHeight = spec.canvas.height ?? DEFAULTS.height
  const existingFit = spec.fit
  if (existingFit !== undefined && (!isPlainObject(existingFit) || existingFit.mode !== 'contain')) {
    throw new GenesisError('fit 必须是 {width,height,mode:"contain"} 对象。', 'BAD_GVL')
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

  if (!Array.isArray(spec.layers)) throw new GenesisError('GVL 必须包含 layers 数组。', 'BAD_GVL')
  if (spec.layers.length > MAX_LAYERS) {
    throw new GenesisError(`layers 过多（${spec.layers.length} 层，最多 ${MAX_LAYERS} 层）。`, 'BAD_GVL')
  }
  if (spec.layers.some((layer) => !isPlainObject(layer) || typeof layer.type !== 'string' || layer.type === '')) {
    throw new GenesisError('layers 中每一项都必须是带 type 字符串的对象。', 'BAD_GVL')
  }
  if (spec.post !== undefined && !Array.isArray(spec.post)) throw new GenesisError('post 必须是数组。', 'BAD_GVL')
  if (Array.isArray(spec.post)) {
    for (let i = 0; i < spec.post.length; i++) {
      if (!isPlainObject(spec.post[i])) throw new GenesisError(`post[${i}] 必须是对象。`, 'BAD_GVL')
    }
  }
  if (spec.palette !== undefined && !isPlainObject(spec.palette)) throw new GenesisError('palette 必须是对象。', 'BAD_GVL')
  if (spec.vars !== undefined && !isPlainObject(spec.vars)) throw new GenesisError('vars 必须是对象。', 'BAD_GVL')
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
    throw new GenesisError('dither 必须是非负数字。', 'BAD_GVL')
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
        to: 1.0, label: 'contrast 数值过低（乘数 0.04=仅留4%对比，几乎整图灰）' })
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
  if (typeof text !== 'string') throw new GenesisError('规划模型没有返回文本。', 'PLAN_BAD_JSON')
  const raw = text.replace(/^\uFEFF/, '').trim()
  if (raw === '') throw new GenesisError('规划模型没有返回任何内容。', 'PLAN_BAD_JSON')
  if (raw.length > MAX_PLAN_CHARS) {
    throw new GenesisError('规划模型返回的文本过长，已拒绝解析。', 'PLAN_BAD_JSON')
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
  const detail = lastError instanceof Error ? lastError.message : '未知原因'
  throw new GenesisError(`规划模型没有返回合法的 GVL JSON（${detail}）。`, 'PLAN_BAD_JSON')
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
export const PLAN_SYSTEM_PROMPT = `你是 Genesis Studio 的 GVL 场景规划器。根据用户的画面描述，写一个合法、可直接渲染的 GVL 1.1 场景 JSON。
只输出一个 JSON 对象：不要 Markdown 代码围栏，不要解释，不要前后缀文字。根对象必须有 "gvl": "1.1"。
最高优先结构规则：描述人物/人形必须用 type:"figure" 关节 layer，禁用 SDF 胶囊/圆片组拼人体；指定部位接触必须写顶层 connections 的 aPart/bPart，并用 IK/关节让它们真正贴合，不能用阴影冒充。以用户消息的【必须满足的结构契约】为准。

GVL 1.1 语法摘要（新规划协议，r5.1）
- 顶层：gvl ("1.1"), name, description, style, canvas, seed, palette, vars, anchors, masks, layers, connections（指定部位接触时必填）, poses, post, dither, art（可选）。
- canvas: {"width": 整数 64..1536, "height": 整数 64..1536, "background": "#rrggbb", "supersample": 1 或 2}。
- 颜色: "#rrggbb"、"#rgb"、palette 里的名字，或 [r,g,b]（0..1 或 0..255）。blend: normal|add|screen|multiply|overlay。
- 表达式（field/sdf/alpha 字段字符串）可用: x, y（逻辑像素）, u, v（0..1; v=0 顶部）, aspect, W, H, seed, pi；sin, cos, tan, exp, log, sqrt, abs, min, max, clip, floor, ceil, round, arctan2, hypot, step(edge,x), smoothstep, mix, luma, mirror_y(y,axis), mirror_x(v,axis)；noise(x,y,seed=0), fbm(x,y,octaves=5,lacunarity=2.0,gain=0.5,seed=0), ridge(...), turbulence(...)；SDF: sd_circle(x,y,cx,cy,r), sd_box(x,y,cx,cy,hw,hh), sd_roundbox(x,y,cx,cy,hw,hh,r), sd_ring(x,y,cx,cy,r,width), sd_segment(x,y,ax,ay,bx,by), sd_ellipse(x,y,cx,cy,rx,ry), sd_triangle(x,y,ax,ay,bx,by,cx,cy), sd_polygon(x,y,[[x0,y0],...]), sd_polyline(x,y,[[x0,y0],...]), sd_capsule(x,y,ax,ay,bx,by,r), sd_bezier(x,y,x0,y0,x1,y1,x2,y2,x3,y3,steps=18), sd_arc(x,y,cx,cy,r,a0,a1), sd_ellipse_rot(x,y,cx,cy,rx,ry,deg), rot_x(x,y,cx,cy,deg), rot_y(x,y,cx,cy,deg), polar_r(x,y,cx,cy), polar_a(x,y,cx,cy), smin(a,b,k)。表达式内可用 pal["名字"] 与 np。不要 import、不要读文件或联网。
- layers 是有序数组（先画的在下），每层可带 id、visible、opacity（0..1）、blend。类型：
  * gradient: stops:[[pos,color],...]；direction: "vertical"|"horizontal"|"diagonal" 或 angle（度，0=上→下，90=左→右）；kind:"radial" 时用 center:[u,v], radius（min(W,H) 的比例）；可选 alpha 表达式。
  * solid: color, alpha（数字或表达式）。
  * field: field（标量表达式，可为数组）, colors:[[value,color],...]，或 color_a/color_b + lo/hi，或 color；alpha 可选。
  * sdf 约定（普通半平面尤其注意）：**负值=内部填充，正值=外部；y 向下，v=0 顶部**。要填边界以下（y>boundary）请写 “boundary - y”（对下方为负），不要写 “y - boundary”（那会填满边界以上）。
  * **后发 / 发光 / 太阳**：人物长发直接用 figure 的 paintHair:'long'（可加 hairSway），**不要**再单独放 sd_ellipse / hair 图层盖住头部；rimLight 等边光禁止用不透明底色的整屏 field + screen（会整图染色），只能是被主体 mask 裁切的局部透明短笔触；不要强加额外全屏光层。太阳/月亮的圆盘和反光必须避开人物、头发和手的外轮廓（留出无遮挡的太阳）。
  * sdf: sdf（有符号距离表达式，像素单位）, fill, 可选 stroke（线宽；0/缺省=无描边）、stroke_color、aa（默认 1）、mask（0..1 表达式，乘 alpha）、shade{light:[x,y,z],depth,ambient,strength,specular,shininess}、detail{bevel,bevel_color,bevel_strength,seams:{x,y,width,color,strength},rivets:{count,radius,color,side,inset},glow:{width,color,strength}}。**GVL 1.1 语义**：fill+stroke 同时画填充和描边；fill:"none" 仅描边；stroke:0 或省略=只填充。旧 1.0 的“写入 stroke 就只有空心圈”只保留在 1.0 旧稿，新计划不要用旧语义。
  * path（R15 受限三次贝塞尔路径，有机轮廓/动势，避免只能圆方块胶囊拼人物）：{type:"path", id, path:[["M",x,y],["L",x,y],["C",x1,y1,x2,y2,x,y],... ,["Z"]], fill:"#rrggbb"|"none", stroke:"#rrggbb", stroke_width:数字|[w0,w1,...]（沿整条路径弧长线性插值的粗细变化，0..64个数；无描边可省）, opacity, blend, mask}。只允许 M/L/C/Z（大写）；坐标是逻辑画布像素 x,y（不是归一化 u,v），每段 C 的 x1,y1,x2,y2 是绝对控制点，终点x,y。闭合填充必须每条子路径以 Z 收尾；开线条用 fill:"none"+stroke。图层数组顺序决定遮挡（后画的在上）；坐标可用 anchors/vars 的数值表达式（如 anchors["手"][0]）。路径点/命令/采样超限、非有限值、未闭合 fill、未知op会被拒绝；不猜意图不做模板。多条 M 子路径为并集填充（不挖洞）。 人物/衣摆/动物/植被/云气/伞面等有机形体优先用 C 曲线 path，不要只用圆、方块、胶囊拼轮廓。
  * 命名为 masks: 顶层 masks:{名字:{sdf:"sd_roundbox(...)"}} 或 0..1 表达式。任意层/组 mask:"名字" 表示只在里面可见，mask:"!名字" 表示外面可见，或 {ref:"名字",invert:true}。同一个门窗开口的远景层/框/前景必须全部引用同一 mask 名字，坐标一律画布坐标（不要重复写反向 smoothstep）。有序 layers 的正常覆盖就是内外的遮挡关系。
  * **禁止前向引用 / 占位 mask**：mask 只可引用顶层 masks 已定义名或**本层之前**已出现的图层 id；绝不可引用后面的图层 id，也绝不可写一个透明 solid 当占位 mask（alpha:0 / opacity:0）。先用 horizonLine / 岸线等可信几何在顶层 masks 里显式定义 sea/sky/shore 表达式，再给层使用；不能无定义 mask 就渲染。海面反光层（sunReflect 等）必须有水域 mask 且放在 sea 之后，绝不能在没有 mask 的情况下用 exp(-(y-horizon)/…) 往上照亮天空。
  * **有效 mask 例子 / 禁止占位**：顶层 mask 字符串是 0..1 覆盖率（不是 sdf）：若 horizonY 锚点存在，sky 写 clip((horizonY-y)/2,0,1)、sea 写 clip((y-horizonY)/2,0,1)；有可信 shoreY 时 sea 再乘 clip((shoreY-y)/2,0,1) 限在水域。直接写 y-horizonY 会把天空反到水下。只有 {sdf:"..."} 才是负内正外，sky sdf 应 horizonY-y。禁止 anchor_y_placeholder、TODO、待补 等占位名，禁止指望预检修复；没有可靠水线/岸线锚点就不要编造，留空/换可靠几何。
  * **不要发光描边 / 胶囊边光**：不要用胶囊、亮条、或多层蒙版沿头发/肩/衣裤外轮廓描一圈发光；边光只能是衣料或毛发轮廓内的局部小面/短笔触，不形成连续亮环。
  * group: {name:"对象名", layers:[...], target?{center:[u,v],width,rotation,skew,priority}, groundShadow?{opacity,widthScale,height,offsetY,color}, mask?}。所有属于一个对象/设施的部件放同一个 group；group 作为一个整体变换（target 的宽是未旋转时组宽的画布比例，rotation=旋转角度，skew=水平斜切角度，两者独立）；groundShadow 会在变换后按组底边自动加接触阴影。group 子层不再有独立 group，坐标同时使用画布坐标系。不要做双重变换：service 写入 target 后不要再手动改同组坐标。 groundShadow 只给确实接地的对象；不要给天空/背景/云/漂浮物/全幅层加；要小、贴近脚或底边：widthScale 0.5–0.9、height ≤0.04、offsetY≈0，不要造巨大椭圆。引擎现在按最下方接触带（脚/底座）算阴影宽，不是按整组（含手臂）bbox。
  * figure（人物通用骨架，仅用于需要关节结构的人形；不是物体模板）：{type:"figure", id,name, joints:{head,neck,chest,pelvis,shoulder_l/r,elbow_l/r,wrist_l/r,hip_l/r,knee_l/r,ankle_l/r:[u,v]}, radii:{head,neck,chest,pelvis,shoulder,hip,trapezius,upper_arm,forearm,thigh,shin,hand,foot,belt,part}, colors:{skin,shirt,pants,hair,shoe,belt}, facing:"left"|"right"|"back", ik:[{root,joint,end,target:[u,v],lengths:[上段,下段],bend:1}], support:[[u,v],...]}。joints 用归一化画布坐标；radii 每个数值都按**画布高度**的比例计（不是像素/宽度；缺省走默认），IK lengths 同样按画布高度；可把姿态放顶层 poses:{名字:{joints,ik,radii,colors,facing,support}} 再在 figure.pose:"名字" 切换。facing 必须从头到脚统一：left→鼻/鞋尖向左，right→向右，back→无鼻/头发盖头/鞋对称不伸趾向；同组内不要混用朝向。体积用锥形胶囊/椭圆，按 facing 定前后肢与鼻朝；肩→肘→腕/髋→膝→踝不要共成直管，肘膝要略折或用 IK 自然弯曲，手要从袖口露出，肩颈用斜率不要方块肩；脚底贴 support 不要悬空。引擎 stats.figures 报质心、头身、IK 可达、support_ok（COM 投影在 support 的横向范围内）。figure 没有 target；需要整体位移/旋转/缩放时请把 figure 放进 group 并设 group.target。 人物由应用默认用 renderer:"blender"（本机 Blender 5.3 后台建真实三维网格、衣装/头发/手足与灯光，透明人物层回合成；不可用或失败自动退回本地 figure，不报假成功）。只有用户自然语言**明确要求平面/2D/矢量**时，才写 renderer:"local"；不要因为想简化/省时擅自写 local，否则普通计划会被应用按非平面默认纠正为 blender。用户明确要求指定部位接触时，优先把人物放进 group 并用 connections {a,b,aPart,bPart}（如 hand_r/shoulder_l）；把 IK target 落在对方该部位附近，规划后核验 IK 可达/support_ok，不能只让整组轮廓相碰。不要把非人形硬塞进 figure。 托物/搬箱/提篮：figure 可选 hold:{object:"box",bounds:[x0,y0,x1,y1],hands:{r:{mode:"support_bottom",anchor:[u,v],thumb_side:"right",fingers:4},l:{mode:"wrap_corner",corner:"left",anchor:[u,v],thumb_side:"left",fingers:3}}}；object 必须是随后绘制且包含被托物的 group id，figure 用 renderer:"paint2d" 且在该 group 之前；paint2d 改画掌托底+前手指/拇指绕边，并在该 group 之后叠前手遮挡（无 hold 的 figure 不变）。bounds 是物体正面归一化包围盒，anchor 是接触点，thumb_side/fingers 控制绕边与数量。 target 必须是同一容器中 figure 之后的单个直接 layer/group id；figure 与物体同组可共同变换；缺失/透明/错序/无承托或无效 anchor 时拒绝跨层并保留同层完整手。
  * 开口/窗/框：先定义 masks.opening；窗外远景每个层和窗框可分别使用 mask:"opening"/"!opening"（或同组 mask）。这对任何开口通用，不需要主题词。
  * bloom/saturation/contrast/vignette/grain/tint 必须放 post，不能放 layers。
  * stars: count, seed, x_range:[a,b], y_range:[a,b], radius:[rmin,rmax], brightness:[bmin,bmax], color。
  * text: text, x, y, size, font ("sans"|"serif"|"songti"|"arial"), color, anchor（Pillow anchor，默认 "mm"）, align, spacing, tracking。
  * blur: radius（模糊当前已绘像素）。
  * raycast3d: camera{position,look_at,fov_deg}, sky{stops:[[仰角 -1..1, color],...], glow?}, ambient, exposure, lights[{type:"directional"|"point",...}], materials{name:{albedo,roughness,metal,emissive}}, objects[{shape:"plane"|"sphere"|"box"|"torus"|"capsule"|"ellipsoid", ..., material}], shadows, max_steps, tmax, epsilon, step_factor, ao, fog。3D 明显更慢，只在用户要 3D/室内/产品渲染且值得时用；否则优先用 2D。
- post: [{type:"bloom",strength,threshold,radius}, {type:"saturation",amount}, {type:"contrast",amount}, {type:"vignette",strength,power}, {type:"grain",amount,mono}, {type:"tint",color,amount}]。
  范围很重要：saturation/contrast 的 amount 是乘数，1.0=不变；轻微增强用 1.03–1.1（不是 0.04！contrast 0.04 会把画面压成灰）；grain 用 0.01–0.03。
- anchors: {名字:[x,y]} 供非人物 SDF 部件/水线共享；表达式用 anchors["膝盖"][0] 读。人物四肢与鞋不要用 anchors + SDF 重画，必须用 figure joints/IK；倒影 y 用 mirror_y(原始 y, anchors["水线"])。
- connections: 顶层可选数组，仅声明真实跨 group 的接触/附着：[{a:"组A",b:"组B",maxGap:2}]。a/b 必须是顶层 group 或 figure 的 name/id，maxGap 是逻辑像素阈值（可省略，默认约 min(W,H)*0.008）。同组部件不要写 connections：共享 anchors 名并让形状重叠。不要给无关邻近物/天空写 connections；受遮挡关系由 layers 顺序（先画在下、后画在上）表达。service 只对明确 contact 在实测断开时按最近像素做有界局部平移，不改层序/用户 @{} target。 接触若只发生在两个组的特定部位，connections 项可加 aPart/bPart（层 id 或 name）；figure 可用关节名 wrist_r/ankle_l 或别名 hand_r/foot_l/shoulder_l；只测这两个变换后的实际部位掩膜，其他部位重叠不算接触；未知部位不瞎猜。
- 如果用户写 @{对象名|...} 精确构图，必须建立 name 完全相同的 group，组内含该对象所有部件；本地 service 会确定性写入同一个 group 的 target。不要自己再算或重复 transform。
- 没有数字时，按自然语言推断焦点/主次/前后左右，并把每组放进合适的位置；简单短句也可以只给主题。
- 新 1.1 scifi 计划：服务会补 styleKit:"scifi"；未写 detail 的 SDF 会按 material 自动获得受光/高光/倒角。必须给自然表面标 material:"skin"/"water"/"sky"/"hair"/"cloth"/"foliage" 或 protect:true，它们不会被机械增强；金属/玻璃/橡胶用 metal/glass/rubber。环境（路、梁、墙板）也要设 material 或 detail 以统一机械语言。
- 不要写未知字段、注释、Python/JS 代码、外部图片 URL 或文件路径；字符串正确转义。
- 通用光色/空间（可选顶层 art，引擎实际执行，不是滤镜）：{"light":{"color":"#ffd8a8","strength":0.14},"ambient":{"color":"#58728c","strength":0.10},"haze":{"color":"#c9d7e2","amount":0.14,"horizon":0.43,"band":0.18},"focus":{"center":[0.5,0.55],"inner":0.25,"outer":0.85,"amount":0.3}}。light 是加色光（提亮/暖高光），ambient 是冷暗部（不是全局染色）；haze 仅在视平线带产生空气透视；focus 对焦点外软虚。没有把握就不写；旧稿无 art 分支。颜色关系：高光偏光的颜色、阴影偏环境色，物体固有色不能丢；互补色只做小面积强调。空间：先定视平线/消失点，近大远小，前后遮挡，远层降对比偏冷、近层锐且实，只留一个焦点。

创作要求
1. 忠实表达用户描述的主体、场景、构图、光线、色彩、材质与氛围，形成清晰层次：背景 → 中景 → 主体 → 细节 → 光效/后处理。
2. 常用组合：gradient 天空/背景 + field/fbm 氛围 + 多个 sdf 拼出非人物主体/器物/建筑（人物必须用 figure 关节 layer，禁止用 SDF 胶囊/圆片组拼人体）+ stars/bloom/vignette/grain 做气氛。主体尽量用明确的形状 + 高光 + 暗部，避免只有抽象纹理。
3. 画幅、seed、supersample 使用用户消息给出的值（调用方会以同样数值覆盖）。
4. layers 建议 6–24 层（不要超过 40 层）；只使用上面列出的类型和字段。只输出 JSON，任何解释都会导致解析失败。
5. 若用户明确要求“严格限色/只用 N 色/套色木刻极简”，post 不要使用 grain、vignette、bloom、tint 等会加颜色/噪声的效果；不要加 dither；contrast/saturation 保持 1.0。若用暗角/噪声就不算严格限色。`

/** Learned reusable composition checks (from Phase 4/7 failures + practice). */
export const CRAFT_PLAN_HINTS = Object.freeze([
  '轮廓/虚实：先确定一个清楚主体剪影；关键轮廓或明暗交界至少一处锐利，次要用软边。别让全画面同硬度。',
  '比例/透视/遮挡：先写视平线与灭点，再摆大小；前后物体发生遮挡并在接触处相接，不能悬空。',
  '明度分组/主体：压缩成 3–4 个主要明度组，主体与紧邻背景至少差一组；不要所有物都同一灰度。',
  '统一光源/接触阴影：全画面一个主光方向；投影方向一致，接触处加深；亮面别到处开花。',
  '材质边缘：金属/玻璃有窄高光与硬边，布/木/纸有较软边和纹理；材质靠形状与边缘差别，不靠标签。',
  '疏密/留白：只设一个主焦点；保留约 25–35% 安静区，不让四边都塞满。除非用户明说“铺满/满版”。',
  '配色关系：3–5 个主色 + 一个少量强调色；先组织冷暖/明度关系再补细节。',
  '笔触：方向顺着形体和光，同一区域连贯；不要整屏同一种斜纹或装饰；低对比需求保持低对比。',
  '严格限色/数量优先于风格效果：若用户说只用 N 色/严格限色，不新增颜色、不撒装饰。',
])

export const ART_THEORY_HINTS = Object.freeze([
  '光色：RGB 光相加；颜料/覆盖色按减色理解（互补会变灰/暗），不要把 RGB 混合当颜料。定一个主光色与环境光色；亮面偏光色、暗面偏环境色，保留物体固有色，不用全屏染色。',
  '明暗：先分亮/灰/暗三组，再画明暗交界、反光与投影；投影方向与主光一致，接触处加深。互补色和冷暖关系只作主次关系，不做整图滤镜。',
  '空间：先定视平线与消失点；相同物体近大远小，重叠产生遮挡，远山/远层降对比、偏冷、边缘略虚；前景清楚，只留一个焦点。',
  '若已写 `art`，按字段组合光/环境/空气/焦点；未写不自动加。真实短句优先内容，不把“风景”一律画成水墨，不擅加船、鸟、人物。',
])

/** Round-7.1 small executable contact contract (generic, not object-specific). */
export const CONNECTION_PLAN_HINTS = Object.freeze([
  '接触/连接：非人物部件保持同一 group，共用 anchors 的关节名并让形状重叠；人物必须用 figure 的 joints/IK，禁止另用 SDF 拼人。跨 group/figure 的指定部位接触必须写顶层 connections:[{a,b,aPart,bPart,maxGap:2}]；只在真实接触/附着处写，不要给相邻但无关的物体乱加。',
  '遮挡关系：用 layers 的先后（先画在下、后画在上）表达；不要用置顶/重排来伪造连接。用户 @{} 指定的位置/角度优先，连不上或双方都明确固定时保留原状并记录。',  '明确部位要求：说清两个人物的哪个关节部位（手/肩等）相碰；必须写 connections 的 a/b（figure name/id）及 aPart/bPart（如 hand_r/shoulder_l），用 IK/关节坐标把两指定部位对准；按 stats.figures 的 IK 可达/support_ok 与修复记录核验，整体轮廓重叠或一个阴影不能当作部位接触。',
  '物体承托不是人手相碰：搬/托/抱/提/拎/端/拿/握/抓/举/抬物体时，用 figure 的 pose.hold（object 引用目标 group/layer id、bounds、hands），不要写 connections 或把人手要求成握手；目标须是 figure 之后同/父容器的直接可见 sibling，figure.renderer 用 paint2d；双手/单手要与 hold.hands 一致；缺目标、不可见/失效、错序、手数冲突或实图 hold 证据不足都不通过，只有结构数据时待核。',
])

/** Round-5 structural playbook. Reusable construction rules, not subject templates. */
export const STRUCTURE_PLAYBOOK = Object.freeze([
  '先用大形定轮廓、再放部件和遮挡、再给受光/背光面与材质高光；顺序反了就只剩纹理。',
  '人物：必须用 type:"figure" 的完整关节链（头颈胸盆、双肩肘腕、双髋膝踝），不要用 sd_ellipse/sd_capsule/sd_polyline 拼人体。头身比成人约 7–8、儿童约 5；facing 从头到脚一致，IK 解肘/膝，脚落地且 COM 在 support 横向范围内；四肢用锥形量并有肩带/髋带，五官/衣褶只作少量补充；用 stats.figures 的 reachable/support_ok 检查。',
  '山：先画主脊和次脊（连续折线/贝塞尔，有峰谷起伏），再用受光面/背光面分大块；远山降对比、偏冷、略糊，近山清楚；把雾只放在山腰/远处做空气透视。',
  '水：先定岸线（一条弧/折线）和 anchors["水线"]，船底/岸脚要落在同一水线上；水面是低对比的带；倒影必须用 mirror_y(y, anchors["水线"]) 得到同形同色但更暗的镜像，再按波纹扰动；波纹近大远小、按透视线聚集，别满地等距平行长条。',
  '物体：先有识别性的外轮廓，再加能认出物体的 2–4 个特征部件（壶嘴把手/镜头取景器/瓶口瓶肩等）；每个接触处有接地阴影，部件连接处用重叠而不是悬空。',
  '手托物：先明确谁托、托什么、怎么托（单手/双手、掌托底/绕侧缘），必须用 figure.pose.hold 与目标 group/layer 的真实引用；不要用独立手路径、图层名猜测、人手相碰 connections 或整组轮廓重合代替真实承托。',
  '材质靠光形而不仅是颜色：金属/玻璃用窄高光与大对比，布/木/纸用软高光与较细纹理；用 shade、mask 的局部 field 来加，不要全局滤纹盖住主体。',
])

/** Prompt-triggered pre-render composition rule: gives the frame air. */
export function quietMarginForPrompt(prompt) {
  const t = String(prompt ?? '')
  if (/铺满|满版|满画幅|贴边|不要留白|无留白|fill the frame|full bleed/i.test(t)) return 0
  return /留白|呼吸感|空一点|宽松|舒朗|别太挤|不要挤|透气|negative space|breathing room/i.test(t) ? 0.085 : 0
}

export const COMPOSITION_SYNTAX_HELP = '可选精确构图：在提示词末尾加 @{对象名|中心=0.50,0.45|宽=0.28|旋转=12|斜切=6|焦点=主}（一行或并列均可）。中心/宽是画布比例；旋转是角度；斜切是水平 shear 角度；焦点=主/次/背景。不写就由规划器按自然语言推断。'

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
  if (/@\{\s*\}/.test(source)) throw new GenesisError('精确构图 @{} 不能为空。', 'BAD_COMPOSITION')
  const blocks = [...source.matchAll(/@\{([^{}]+)\}/g)]
  if (blocks.length === 0) return { prompt: source, directives: [] }
  const seen = new Set(); const directives = []
  for (const block of blocks) {
    const parts = block[1].split(/\s*[|;；]\s*/).map((v) => v.trim()).filter(Boolean)
    const name = parts.shift()
    if (!name) throw new GenesisError('精确构图 @{...} 缺少对象名。', 'BAD_COMPOSITION')
    if (seen.has(name)) throw new GenesisError(`精确构图对象重名：${name}`, 'BAD_COMPOSITION')
    seen.add(name)
    const d = { name }
    for (const part of parts) {
      let key, value
      const kv = part.match(/^([^=:：]+?)\s*[=:：]\s*(.*)$/)
      if (kv) { key = kv[1].trim(); value = kv[2].trim() } else {
        const kw = part.match(/^(\S+)\s+(.+)$/); if (kw) { key = kw[1].trim(); value = kw[2].trim() } else { key = part.trim(); value = '' }
      }
      const norm = key.toLowerCase().replace(/\s+/g, '')
      if (['中心', 'center', 'position', '位置', '焦点位置'].includes(norm)) {
        const v = value.replace(/[()（）\[\]]/g, '').split(/\s*[,，]\s*/).map((x) => _compositionNumber(x))
        if (v.length !== 2 || !v.every((x) => Number.isFinite(x) && x >= 0 && x <= 1)) throw new GenesisError(`精确构图 ${name}: 中心需为两个 0..1 的严格数字 x,y。`, 'BAD_COMPOSITION')
        d.center = v
      } else if (norm === 'x' || norm === 'cx') { const v = _compositionNumber(value); if (!Number.isFinite(v) || v < 0 || v > 1) throw new GenesisError('精确构图 x 数字无效（需 0..1）。', 'BAD_COMPOSITION'); d._x = v }
      else if (norm === 'y' || norm === 'cy') { const v = _compositionNumber(value); if (!Number.isFinite(v) || v < 0 || v > 1) throw new GenesisError('精确构图 y 数字无效（需 0..1）。', 'BAD_COMPOSITION'); d._y = v }
      else if (['宽', '占宽', '宽度', 'width', 'w'].includes(norm)) {
        const v = _compositionNumber(value, { percent: true })
        if (!Number.isFinite(v) || v <= 0 || v > 2) throw new GenesisError(`精确构图 ${name}: 宽须为 (0,2] 的严格画布比例（可写 25%）；0.25abc 不合法。`, 'BAD_COMPOSITION')
        d.width = v
      } else if (['旋转', '旋转角', '转角', 'rotate', 'rotation', 'angle'].includes(norm)) {
        const v = _compositionNumber(value, { degrees: true }); if (!Number.isFinite(v) || Math.abs(v) > 3600) throw new GenesisError('精确构图旋转角无效。', 'BAD_COMPOSITION'); d.rotation = v
      } else if (['斜切', '斜切角', 'skew', 'skewx', 'skewdeg'].includes(norm)) {
        const v = _compositionNumber(value, { degrees: true }); if (!Number.isFinite(v) || Math.abs(v) > 60) throw new GenesisError('精确构图斜切角无效（支持 -60..60 度，90 为奇异变换）。', 'BAD_COMPOSITION'); d.skew = v
      } else if (['焦点', '主次', 'focus', 'priority', 'role'].includes(norm)) {
        const p = value.toLowerCase()
        d.priority = ['主', '主要', '主焦点', 'primary', 'main', '1'].includes(p) ? 'primary' : ['次', '次要', 'secondary', '2'].includes(p) ? 'secondary' : ['背景', '环境', 'background', 'env', '3'].includes(p) ? 'background' : null
        if (d.priority === null) throw new GenesisError(`精确构图 ${name}: 焦点只能是 主/次/背景。`, 'BAD_COMPOSITION')
      } else throw new GenesisError(`精确构图 ${name}: 不认识的字段 ${JSON.stringify(key)}。`, 'BAD_COMPOSITION')
    }
    if (d._x !== undefined || d._y !== undefined) {
      if (d.center === undefined) d.center = [.5, .5]
      if (d._x !== undefined) d.center[0] = d._x; if (d._y !== undefined) d.center[1] = d._y
      delete d._x; delete d._y
    }
    directives.push(d)
  }
  const prompt = source.replace(/@\{[^{}]+\}/g, ' ').replace(/\s+/g, ' ').trim()
  if (prompt === '') throw new GenesisError('请只去掉精确构图语法后仍有画面描述。', 'EMPTY_PROMPT')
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
  if (missing.length > 0) throw new GenesisError(`精确构图对象没有同名 group 层：${missing.join('、')}。`, 'COMPOSITION_TARGET_MISSING')
  spec.compositionDirectives = directives.map((d) => ({ ...d }))
  return { applied: directives.length, missing: [], targets: directives.map((d) => d.name) }
}


export const PLAN_STRUCTURE_VERSION = 'r10.2-figure-contact'

/** General obligation detector for people/part contact. Not a subject template:
 * it only tells the planner which structural primitives the language requires.
 * Negated people ("无人") are stripped first so pure landscape stays untouched. */
export function analyzeHumanPlanRequirements(prompt) {
  const raw = String(prompt ?? '')
  let text = raw.replace(/(?:没有|无人|无|不见|空无|绝无|毫无|不留)\s*(?:人|人物|人影|游人|行人|人烟|船只?|舟|帆|飞鸟|鸟)(?:影)?/gu, ' ')
  text = text.replace(/人迹罕至|空无一人|杳无人烟|荒无人烟|不见人烟/gu, ' ')
  let en = raw.toLowerCase().replace(/\b(?:no|without|not any)\s+(?:any\s+)?(?:people|person|humans?|human beings?|figures?|characters?)\b/g, ' ').replace(/\bno one\b/g, ' ')
  const nouns = '人物|人影|人像|人群|人们|人类|老人|小孩|孩子|儿童|少年|少女|男孩|女孩|男子|女子|男性|女性|男人|女人|青年|旅人|行人|游人|游客|顾客|朋友|情侣|夫妻|伙伴|骑士|舞者|画家|歌手|工人|农民|学生|老师|母亲|父亲|婴儿|主人公|男|女|人'
  const zhNum = '[一二两三四五六七八九十百千万亿几多\\d]+'
  function parseNum(v) {
    const unit={十:10,百:100,千:1000,万:10000,亿:100000000}
    if (/^\d+$/.test(v)) return Number(v)
    if (v === '几' || v === '多') return 2
    if (v.length === 1 && /[一二两三四五六七八九]/.test(v)) return ({一:1,二:2,两:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9})[v]
    let total=0, section=0, num=0
    for (const ch of v) { if ('零一二两三四五六七八九'.includes(ch)) num = ({零:0,一:1,二:2,两:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9})[ch]
      else if (unit[ch]) { section += (num || 1) * unit[ch]; if (unit[ch] >= 10000) { total += section; section = 0 } num = 0 }
    }
    return total + section + num
  }
  const humanMatches = []
  let count = 0
  const direct = new RegExp('(' + zhNum + ')\\s*(?:个|名|位|群|对|双)?\\s*(?:' + nouns + ')', 'gu')
  for (const m of text.matchAll(direct)) { humanMatches.push(m[0].trim()); count += parseNum(m[1]) }
  const modified = new RegExp('(' + zhNum + ')\\s*(?:个|名|位|群|对|双)\\s*[^，。；\\n和与及、]{0,14}?的(?:' + nouns + ')', 'gu')
  for (const m of text.matchAll(modified)) { if (!humanMatches.includes(m[0].trim())) humanMatches.push(m[0].trim()); count += parseNum(m[1]) }
  const nounOnly = new RegExp('(?:' + nouns + '|有人)', 'u')
  if (nounOnly.test(text)) { const m = text.match(nounOnly); if (m) humanMatches.push(m[0]) }
  const bareRe = /人(?=\s*(?:在|站|坐|走|跑|蹲|穿|背|靠|看|望|笑|哭|手|肩|身|们|与|和))/gu
  for (const m of text.matchAll(bareRe)) humanMatches.push(m[0])
  const enHuman = /\b(?:people|persons?|human(?:s)?|man|men|woman|women|girls?|boys?|children|child|kids?|friends?|couples?|travell?ers?|walkers?|hikers?|dancers?|artists?|workers?|players?|students?|teachers?|visitors?|passengers?|someone|somebody|villagers?|citizens?)\b/gi
  for (const m of en.matchAll(enHuman)) humanMatches.push(m[0])
  const enNums = { one:1, two:2, three:3, four:4, five:5, six:6, seven:7, eight:8, nine:9, ten:10, several:2, many:3, a:1, an:1 }
  const enNumRe = /\b(one|two|three|four|five|six|seven|eight|nine|ten|several|many|a|an|\d+)\s+(?:(?:young|old|little|tall|short|quiet|lone|traveling|travelling|standing|walking|nearby|other)\s+){0,3}(?:people|persons?|humans?|men|women|girls?|boys?|children|friends?|travell?ers?|dancers?|artists?|workers?|players?|students?|teachers?|visitors?|passengers?)\b/gi
  for (const m of en.matchAll(enNumRe)) count += (Number.isFinite(Number(m[1])) ? Number(m[1]) : (enNums[m[1].toLowerCase()] ?? 1))
  const evidence = [...new Set(humanMatches.filter(Boolean))].slice(0, 6)
  let requiresFigure = evidence.length > 0
  if (requiresFigure && /\bcouple\b|\bboth\b|情侣|夫妻|二人|俩人|两人|两位|一对/.test(raw)) count = Math.max(count, 2)

  // Generic object-support obligation: a person carries/holds an inanimate object.
  // This is distinct from human-to-human part contact (handshake, hug, shoulder touch).
  const objectHeads = ['纸箱','纸盒','箱子','木箱','货箱','快递箱','箱体','木筐','竹筐','篮子','筐','水桶','木桶','桶','包裹','货物','行李','背包','手提包','袋子','袋','书本','书','画框','相框','花盆','盆子','盆','盘子','碗','杯子','瓶','瓶子','壶','工具','器材','乐器','设备','机器','零件','家具','椅子','桌子','凳子','重物','物品','物件','东西','物体','砖块','砖','木板','木头','石块','石头','箱','盒','篮'].sort((a,b)=>b.length-a.length)
  const zhObjAlt = objectHeads.join('|')
  const zhSupportRe = new RegExp('(搬运|搬动|搬起|搬着|搬走|搬进|搬出|搬|托举|托起|托住|托着|端起|端着|端住|端|抱起|抱着|抱住|抱|提起|提着|提住|拎起|拎着|拿起|拿着|拿住|握住|握着|抓稳|抓住|抓着|举起|举着|抬起|抬着|抬住|抬|扛起|扛着|扛)(?:着|了|过)?\\s*(?:[一二两三四五六七八九十百千万亿几多\\d]+\\s*(?:个|只|口|件|张|把|台|辆|条|块|堆|袋|包|盒|箱|篮|桶|盆|盘|串|束|杯|瓶|本|支|根|套)?\\s*)?(?:[大中小旧新重轻长宽高厚薄硬软破]+)?(' + zhObjAlt + ')', 'gu')
  const negSupportZh = /(?:不|不要|别|勿|不能|不会|无需|不需要|没有|没|并非|并不|不打算|不想|免得|避免|禁止|拒绝|从不|毫不|不得)(?:再|去|会|能|要|打算|愿意|曾经|曾|在|正在|人|有人|人在|有|存在|直接)?\s*$/u
  const zhCarrierRe = new RegExp('(' + zhNum + ')\\s*(?:个|名|位|群)?\\s*人', 'u')
  const clauseBefore = (s, idx) => s.slice(0, idx).split(/[，。；;,.!?！？\n]/).pop()
  const holds = []
  for (const m of raw.matchAll(zhSupportRe)) {
    const pre = raw.slice(Math.max(0, m.index - 24), m.index)
    if (negSupportZh.test(pre)) continue
    const cp = clauseBefore(raw, m.index)
    let handCount = null
    if (/双手|两只手|两手|双掌/.test(cp)) handCount = 2
    else if (/单手|一只手|一手|单掌/.test(cp)) handCount = 1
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

  const contactZh = /(?:相贴|相碰|相触|接触|紧贴|贴着|贴住|碰着|碰到|牵手|牵着手|手拉手|手牵手|握着手|握手|拥抱|相拥|搂着|搂住|挽着|依偎|相依|背靠背|挨着|靠着|倚着|搭着|搭在|抱着|扶住|扶着|拄着|摸着|拿着|握着|抓着|牵着|提着|托着|按着|背着|扛着|头靠|靠在)/g
  const negZhBefore = /(?:不|不要|别|勿|不能|不会|无需|不需要|没有|没|无|并非|并不|不打算|不想|免得|避免|禁止|拒绝|从不|毫不|不得)\s*(?:再|去|会|能|要|互相|彼此|相互|发生|有|存在|直接)?\s*$/u
  const contactMatches = []
  for (const m of contactText.matchAll(contactZh)) { const pre = contactText.slice(Math.max(0, m.index - 14), m.index); if (!negZhBefore.test(pre)) contactMatches.push(m[0]) }
  const contactEn = /\b(?:touch(?:es|ed|ing)?|contact(?:s|ed|ing)?|against|holding hands?|hand[- ]in[- ]hand|hands? (?:touch|meet)|arms? around|hug(?:s|ged|ging)?|embrac(?:e|es|ed|ing)|back[- ]to[- ]back|shoulder[- ]to[- ]shoulder|shoulders? (?:touch|meet)|leaning (?:on|against)|lean(?:s|ing)?|resting (?:on|against)|rest(?:s|ing)? (?:on|against)|linked arms?|arm in arm|kiss(?:es|ed|ing)?|handshake|holding|holds?|holding a|carrying|carries)\b/gi
  const negEnBefore = /\b(?:no|not|never|without|don'?t|doesn'?t|do not|does not|avoid(?:s|ing)?|prevent(?:s|ing)?)\s+(?:\w+\s+){0,2}$/i
  for (const m of contactEnText.matchAll(contactEn)) { const pre = contactEnText.slice(Math.max(0, m.index - 28), m.index); if (!negEnBefore.test(pre)) contactMatches.push(m[0]) }
  const partDefs = [
    {id:'shoulder', re:/肩(?:膀|部|头)?|双肩|shoulders?/i, parts:['shoulder_l','shoulder_r']},
    {id:'hand', re:/手掌|手指|手背|双手|单手|手部|手腕|手(?!(?:表|机|套|镯|杖|册|续|艺|工|枪|帕|链|电|提|袋|包|稿|段|书|语|舞|球))|hands?|fingers?|palms?/i, parts:['hand_l','hand_r','wrist_l','wrist_r']},
    {id:'arm', re:/手臂|胳膊|双臂|臂(?!力|章)|arms?|elbows?/i, parts:['upper_arm_l','upper_arm_r','forearm_l','forearm_r','elbow_l','elbow_r']},
    {id:'back', re:/后背|背部|背对背|背靠背|背(?:靠|贴)|backs?/i, parts:['chest','pelvis']},
    {id:'chest', re:/胸口|胸前|胸部|胸膛|胸(?=口|前|部|膛|贴|靠|碰)|chest|torso/i, parts:['chest']},
    {id:'head', re:/头部|头顶|额头|脸颊|脸|头(?=靠|抵|碰|贴|枕|顶|发|巾|盔|低|抬|转|侧|歪|颅)|heads?|faces?|foreheads?/i, parts:['head']},
    {id:'waist', re:/腰部|腰际|腰围|腰|waist|hips?/i, parts:['pelvis','hip_l','hip_r']},
    {id:'knee', re:/膝盖|膝(?:部)?|knees?/i, parts:['knee_l','knee_r']},
    {id:'foot', re:/脚(?:掌|踝|趾|尖|跟|背|部)?|feet|foot|ankles?/i, parts:['ankle_l','ankle_r','foot_l','foot_r']},
    {id:'elbow', re:/手肘|肘(?:部)?|elbows?/i, parts:['elbow_l','elbow_r']},
  ]
  const cats = partDefs.filter(d => d.re.test(contactText) || d.re.test(contactEnText)).map(d => d.id)
  if (/拥抱|相拥|怀?抱|搂|hug|embrac/i.test(contactText + ' ' + contactEnText) && !cats.includes('arm')) cats.push('arm')
  if (/牵手|手牵手|手拉手|握手|握着手|hand in hand|holding hands|handshake/i.test(contactText + ' ' + contactEnText) && !cats.includes('hand')) cats.push('hand')
  if (/背靠背|back[- ]to[- ]back/i.test(contactText + ' ' + contactEnText) && !cats.includes('back')) cats.push('back')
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
  lines.push('- 人物：' + (r.evidence.join('、') || '画面人物') + ' ⇒ 必须输出 type:"figure" 的关节骨架 layer（至少 ' + r.minFigures + ' 个）；不要把人物画成 group 里的 SDF 胶囊/圆片，不要用阴影/圆头暗指人。每 figure 的 joints 给全头颈胸盆+双肩肘腕+双髋膝踝，facing 一致，radii 按画布高度；姿势优先用 poses+IK 对齐。')
  if (r.requiresPartContact) {
    const opts = r.contactParts.map(c => c + '→' + (r.contactPartOptions[c] || []).join('/')).join('；')
    lines.push('- 指定部位接触：' + (r.contactEvidence.join('、') || '部位接触') + ' ⇒ 必须写顶层 connections 数组（如 {a,b,aPart,bPart,maxGap:2}）；a/b 用 figure 的 name/id，部位用下列合法关节：' + opts + '。接触必须由 IK/关节坐标与形状实际贴合，不能只靠阴影或整体轮廓重叠。')
  }
  if (r.requiresHold) {
    lines.push('- 托物/承托（' + (r.holdPhrases?.join('、') || '手托物') + '）：这是物体承托，不是人手相碰，不要写 connections/握手。必须用 type:"figure" 的 pose.hold 真正托住目标：hold.object 引用目标对象 layer/group 的 id；目标须是 figure 之后、同容器/父容器中的唯一直接 sibling，且可见、不透明；bounds 用目标正面归一化包围盒；至少一只手 mode:"support_bottom"；figure.renderer 用 "paint2d"。')
    if (r.holdHandCount === 2) lines.push('- 明确双手：hold.hands 必须同时包含 l 和 r 两只手。')
    else if (r.holdHandCount === 1) lines.push('- 明确单手：hold.hands 必须且只能包含一只手。')
    else if ((r.holdHandCounts || []).length > 1) lines.push('- 本提示同时出现不同手数要求；请按各承托动作分别安排，服务会按明确手数检查冲突。')
    lines.push('- 承托数量与证据：至少 ' + r.minHoldFigures + ' 个 figure 带 hold；缺目标、目标不可见/失效、顺序错误、手数冲突或实图 hold 未应用都不通过；只有结构数据、没有实际渲染 hold 证据时标记“待核”（hold-evidence-pending）。目标：' + (r.holdTargets?.join('、') || '被托物') + '。')
  }
  lines.push('- 以上是硬性结构契约；服务将检查 layer/字段与实际接触结果。未满足会明确标记“结构未满足”，不会自动重试或编造骨架。')
  return lines.join('\n')
}

export function buildPlanUserMessage({ prompt, width, height, seed, supersample, presetHint, style = 'none', compositionDirectives = [] }) {
  const hint = presetHint
    ? `\n参考方向（只作灵感，不必照抄）：${presetHint}`
    : ''
  const styleHint = STYLE_GUIDANCE[style] ?? STYLE_GUIDANCE.none
  const craft = CRAFT_PLAN_HINTS.map((line) => `- ${line}`).join('\n')
  const structure = STRUCTURE_PLAYBOOK.map((line) => `- ${line}`).join('\n')
  const connections = CONNECTION_PLAN_HINTS.map((line) => `- ${line}`).join('\n')
  const art = ART_THEORY_HINTS.map((line) => `- ${line}`).join('\n')
  const nineLesson = NINE_LESSON_HINTS.map((line) => `- ${line}`).join('\n')
  const scene = SCENE_LANGUAGE_HINTS.map((line) => `- ${line}`).join('\n')
  const directives = Array.isArray(compositionDirectives) && compositionDirectives.length
    ? `\n精确构图指令（service 将确定性写入同名 group 的 target；你只负责建立完全同名的 group 并把它完整包在里面）：\n${compositionDirectives.map((d) => `- ${JSON.stringify(d)}`).join('\n')}\n`
    : ''
  return `画面描述（来自用户）：
"""
${prompt}
"""
${hint}
${humanContractText(prompt) ? '【必须满足的结构契约】\n' + humanContractText(prompt) + '\n' : ''}选定画风：${style}（${styleHint}）
请让场景本身服务这个画风：形状、明暗、边缘、留白与发光应先行设计，不能只靠 afterwards 换色；题材优先，不要自作主张改掉主体。
整场景风格设计：
${scene}
${directives}
通用画技检查（从旧作与正反练习归纳，所有题材适用）：
${craft}
通用美术基础（光色/空间；可组合，不是题材模板）：
${art}
九课理论检查（第九轮；先推理再规划，不是题材模板）：
${nineLesson}
结构表达 playbook（先结构、后细节；通用构造规则，不是模板）：
${structure}
接触/连接契约（只有明确连接才写；不要用重排替代）：
${connections}
请输出 GVL 1.1 JSON。画幅 ${width}×${height}，seed ${seed}，canvas.supersample ${supersample}。只输出 JSON，不要任何额外文字。`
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
