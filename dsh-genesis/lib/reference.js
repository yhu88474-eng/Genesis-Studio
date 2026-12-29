import { zh } from './lexicon.js'
/**
 * Toggleable "reference experience" for the planner.
 *
 * Sources are our own self-created works and verified algorithms only. The
 * input pack carries a safe whitelist: id / kind / title / tags / guidance /
 * origin / styles. No user images, prompts, file paths or private history are
 * ever sent to the model. This is explicit retrieval conditioning, NOT
 * training and NOT a change to model weights.
 */
const KINDS = ['palette', 'composition', 'technique']

export function sanitizeReference(ref) {
  if (ref === null || typeof ref !== 'object') return null
  if (typeof ref.id !== 'string' || !KINDS.includes(ref.kind) || typeof ref.guidance !== 'string') return null
  return {
    id: ref.id,
    kind: ref.kind,
    title: typeof ref.title === 'string' ? ref.title : ref.id,
    tags: Array.isArray(ref.tags) ? ref.tags.filter((x) => typeof x === 'string').slice(0, 12) : [],
    guidance: ref.guidance.slice(0, 600),
    ...(typeof ref.origin === 'string' ? { origin: ref.origin.slice(0, 120) } : {}),
    ...(Array.isArray(ref.styles) ? { styles: ref.styles.filter((x) => typeof x === 'string').slice(0, 6) } : {}),
  }
}

export function formatReferenceContext(references) {
  if (!Array.isArray(references) || references.length === 0) return ''
  const lines = ['', 'Reference techniques (up to three). Do not copy subjects or finished compositions.']
  for (const ref of references) {
    const label = ref.kind === 'palette' ? 'Palette' : ref.kind === 'composition' ? 'Composition' : 'Technique'
    lines.push(`- [${label}] ${ref.title}: ${ref.guidance}`)
  }
  lines.push('Respect the user description if it conflicts with these examples.')
  return lines.join('\n')
}

// A color or time of day alone gives weak evidence for a specific topic.
// Require another tag before selecting a reference on this basis.
// match needs a domain tag or at least two distinct tags.
const WEAK_TAGS = new Set([...zh.weakTags, 'blue','green','yellow','red','white','black','purple','gray','morning','dusk','night','winter','ice','sky','cloud','mist','wind','rain','snow','light','dawn','evening'])

export function matchedReferenceTags(ref, prompt) {
  const text = String(prompt ?? '').toLowerCase()
  const terms = Array.isArray(ref?.tags) ? ref.tags : []
  const aliases = Object.hasOwn(zh.tags, ref?.id) ? zh.tags[ref.id] : []
  const words = ' ' + text.replace(/[^a-z0-9]+/g, ' ') + ' '
  return [...new Set([...terms, ...aliases].filter((tag) =>
    typeof tag === 'string' && tag !== '' && tag !== zh.genericTag && tag !== 'general' &&
    (/^[a-z ]+$/i.test(tag) ? words.includes(' ' + tag.toLowerCase() + ' ') : text.includes(tag.toLowerCase()))
  ))]
}

export function scoreReference(ref, prompt, style = 'none') {
  const matched = matchedReferenceTags(ref, prompt)
  const strong = matched.some((tag) => !WEAK_TAGS.has(tag))
  const topicOk = strong || matched.length >= 2
  let score = topicOk ? matched.length * 2 : 0
  if (Array.isArray(ref.styles) && ref.styles.length > 0) {
    if (style !== 'none' && ref.styles.includes(style)) score += 5
    else if (style !== 'none') score -= 3
  }
  if (ref.fallback === true) score -= 2
  return topicOk ? score : (style !== 'none' && Array.isArray(ref.styles) && ref.styles.includes(style) ? 5 : 0) + (style !== 'none' && Array.isArray(ref.styles) && ref.styles.length > 0 && !ref.styles.includes(style) ? -3 : 0) + (ref.fallback === true ? -2 : 0)
}

/**
 * Pick at most one palette, one composition and one technique. Topic terms
 * choose the candidate; style chooses the technique. If nothing matches, a
 * `fallback` entry is still offered so a toggle-on run never crashes.
 */
export function selectReferences(pack, prompt, style = 'none', limit = 3) {
  const entries = Array.isArray(pack?.entries) ? pack.entries : []
  const chosen = []
  for (const kind of KINDS) {
    const candidates = entries
      .map((ref) => ({ ref, score: scoreReference(ref, prompt, style) }))
      .filter((x) => x.ref.kind === kind)
      .sort((a, b) => (b.score - a.score) || (Number(b.ref.fallback === true) - Number(a.ref.fallback === true)))
    if (candidates.length === 0) continue
    let pick = candidates[0]
    if (pick.score <= 0) {
      const fallback = candidates.find((x) => x.ref.fallback === true)
      if (fallback !== undefined) pick = fallback
    }
    const safe = sanitizeReference(pick.ref)
    if (safe !== null) chosen.push(safe)
    if (chosen.length >= limit) break
  }
  return chosen.slice(0, Math.max(0, Math.min(3, limit)))
}

/** Selection plus explicit hit/gap diagnostics, without changing the safe reference payload. */
export function describeReferenceSelection(pack, prompt, style = 'none', limit = 3) {
  const references = selectReferences(pack, prompt, style, limit)
  const byId = new Map((Array.isArray(pack?.entries) ? pack.entries : []).map((e) => [e.id, e]))
  const hits = references.map((r) => ({ id: r.id, kind: r.kind, title: r.title, matchedTags: matchedReferenceTags(byId.get(r.id) ?? r, prompt), fallback: byId.get(r.id)?.fallback === true }))
  const gaps = KINDS.filter((kind) => !hits.some((h) => h.kind === kind && !h.fallback && h.matchedTags.length > 0))
  return { references, hits, gaps }
}

export { KINDS }
