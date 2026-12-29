import { zh } from './lexicon.js'
import { auditTheoryPlan } from './artCurriculum.js'
import { analyzeHumanPlanRequirements, PLAN_STRUCTURE_VERSION } from './gvl.js'

/** Round-7 generic scene normalizer. Works on GVL groups and SDF details only;
 * never matches object names or prompt keywords. Keeps explicit directive targets. */
function isObj(v) { return v !== null && typeof v === 'object' && !Array.isArray(v) }
function num(v) { return typeof v === 'number' && Number.isFinite(v) ? v : null }
const clamp = (x, a, b) => Math.min(b, Math.max(a, x))

export function normalizeSceneSpec(spec, { prompt = '', width, height } = {}) {
  const report = { changes: [], outOfBounds: [], primaryCount: 0, colorLimit: null }
  const W = Number(width ?? spec?.canvas?.width ?? 960), H = Number(height ?? spec?.canvas?.height ?? 540)
  const explicit = new Set((spec.compositionDirectives ?? []).map((d) => d.name))
  const layers = Array.isArray(spec.layers) ? spec.layers : []
  const prioMap = (p) => {
    if (typeof p === 'number') return p === 1 ? 'primary' : p === 2 ? 'secondary' : p === 3 ? 'background' : null
    const s = String(p ?? '').trim().toLowerCase()
    if (zh.effects.primary.includes(s)) return 'primary'
    if (zh.effects.secondary.includes(s)) return 'secondary'
    if (zh.effects.background.includes(s)) return 'background'
    return null
  }
  const sanitizeDetail = (layer) => {
    if (!isObj(layer.detail)) return
    const d = layer.detail
    if (isObj(d.seams)) {
      for (const k of ['x', 'y']) {
        const n = num(d.seams[k])
        if (n !== null) { const c = clamp(Math.round(n), 0, 4); if (c !== d.seams[k]) { d.seams[k] = c; report.changes.push(`seams.${k}:${c}`) } }
      }
      if (num(d.seams.width) !== null) d.seams.width = clamp(d.seams.width, .4, 3)
    }
    if (isObj(d.rivets)) {
      if (num(d.rivets.count) !== null) { const c = clamp(Math.round(d.rivets.count), 0, 8); if (c !== d.rivets.count) { d.rivets.count = c; report.changes.push(`rivets:${c}`) } }
      if (num(d.rivets.radius) !== null) d.rivets.radius = clamp(d.rivets.radius, .5, 4)
    }
    if (num(d.bevel) !== null) d.bevel = clamp(d.bevel, 0, Math.min(12, Math.min(W, H) * .05))
    if (isObj(d.glow) && num(d.glow.width) !== null) d.glow.width = clamp(d.glow.width, .5, 8)
    // extremer "repeating texture" from prior model outputs is capped by design
    if (num(d.repeat) !== null) d.repeat = clamp(Math.round(d.repeat), 1, 6)
  }
  for (const layer of layers) {
    if (!isObj(layer)) continue
    if (layer.type === 'group' && Array.isArray(layer.layers)) for (const ch of layer.layers) if (isObj(ch)) sanitizeDetail(ch)
    if (layer.type === 'sdf') sanitizeDetail(layer)
  }
  for (const layer of layers) {
    if (!isObj(layer) || layer.type !== 'group' || !isObj(layer.target)) continue
    const t = layer.target
    if (t.priority !== undefined) { const p = prioMap(t.priority); if (p && p !== t.priority) { t.priority = p; report.changes.push('priority:' + p) } else if (!p) { delete t.priority; report.changes.push('drop-priority') } }
    if (Array.isArray(t.center) && t.center.length === 2) {
      for (let i = 0; i < 2; i++) {
        const v = num(t.center[i]);
        if (v === null) { report.changes.push('bad-center'); break }
        if (v > 1 && v <= (i === 0 ? W : H)) { t.center[i] = v / (i === 0 ? W : H); report.changes.push('center-px→ratio') }
      }
      if (num(t.center[0]) !== null && num(t.center[1]) !== null) {
        for (let i = 0; i < 2; i++) if (t.center[i] < 0 || t.center[i] > 1) { t.center[i] = clamp(t.center[i], 0, 1); report.changes.push('center-clamped') }
      }
    }
    if (num(t.width) !== null) {
      let w = t.width
      if (w > 2 && w <= W) { w = w / W; report.changes.push('width-px→ratio') }
      if (w > 1) { w = .95; report.changes.push('width-clamp') }
      if (w <= 0) { w = .02; report.changes.push('width-floor') }
      t.width = w
    }
    const name = String(layer.name ?? layer.id ?? '')
    const isExplicit = explicit.has(name) || t.explicit === true || t.allowBleed === true
    if (num(t.width) !== null && Array.isArray(t.center)) {
      const half = Math.min(.49, t.width / 2)
      const out = t.center[0] - half < 0 || t.center[0] + half > 1 || t.center[1] - half < 0 || t.center[1] + half > 1
      if (out) {
        report.outOfBounds.push(name)
        if (!isExplicit) {
          t.center[0] = clamp(t.center[0], half, 1 - half)
          t.center[1] = clamp(t.center[1], half, 1 - half)
          report.changes.push('group-fit:' + name)
        }
      }
    }
    if (isObj(layer.groundShadow)) {
      const sh = layer.groundShadow
      if (num(sh.widthScale) !== null) sh.widthScale = clamp(sh.widthScale, .1, 2)
      if (num(sh.opacity) !== null) { if (sh.opacity > 1) { sh.opacity = clamp(sh.opacity / 100, 0, .6); report.changes.push('shadow-opacity-pct') } else sh.opacity = clamp(sh.opacity, 0, .6) }
      for (const [k, lim] of [['height', .18], ['offsetY', .12]]) {
        if (num(sh[k]) === null) continue
        if (Math.abs(sh[k]) > 1) { sh[k] = clamp(sh[k] / H, 0, lim); report.changes.push('shadow-' + k + '-px→ratio') }
        else sh[k] = clamp(sh[k], 0, lim)
      }
    }
    if (t.priority === 'primary') report.primaryCount++
  }
  // Only honour image-wide grain/bloom/blur when the prompt actually asks for
  // that look. Ignore explicitly negated effects. Unrequested
  // model additions are dropped for new plans; explicit requests keep caps.
  const intentText = String(prompt).replace(new RegExp(zh.effects.exclude, 'gi'), '')
  const wantsGrain = new RegExp(zh.effects.grain, 'i').test(intentText)
  const wantsBloom = new RegExp(zh.effects.bloom, 'i').test(intentText)
  const wantsBlur = new RegExp(zh.effects.blur, 'i').test(intentText)
  if (Array.isArray(spec.post)) {
    const kept = []
    for (const p of spec.post) {
      if (!isObj(p)) { kept.push(p); continue }
      if (p.type === 'grain' && !wantsGrain) { report.changes.push('drop-unrequested-grain'); continue }
      if (p.type === 'bloom' && !wantsBloom) { report.changes.push('drop-unrequested-bloom'); continue }
      if (p.type === 'grain' && num(p.amount) !== null && p.amount > .012) { p.amount = .012; report.changes.push('grain-cap') }
      if (p.type === 'bloom' && num(p.strength) !== null && p.strength > .45) { p.strength = .45; report.changes.push('bloom-cap') }
      kept.push(p)
    }
    spec.post = kept
  }
  // Top-level blur blurs the whole already-drawn canvas. Unrequested full-frame
  // blur is at most a tiny 0.5px softening; an explicit blur request is capped.
  for (const layer of layers) {
    if (!isObj(layer) || layer.type !== 'blur') continue
    if (num(layer.radius) === null) layer.radius = wantsBlur ? 4 : 0
    if (!wantsBlur && layer.radius > .5) { layer.radius = .5; report.changes.push('blur-unrequested-cap') }
    else if (num(layer.radius) !== null) { layer.radius = clamp(layer.radius, 0, Math.max(2, Math.min(W, H) * .04)); }
  }
  for (const layer of layers) if (isObj(layer) && layer.type === 'stars' && num(layer.count) !== null && layer.count > 40) { layer.count = 40; report.changes.push('stars-cap') }
  // Explicit "N colours" in prompt is preserved as a planning constraint; it is
  // not parsed by object keywords. If set, auto material variation is not added.
  const m = String(prompt).match(new RegExp(zh.effects.palette, 'i'))
  if (m) {
  const raw = m[1] || m[2]; const map = zh.effects.colorCounts
    report.colorLimit = map[raw] ?? Number(raw)
    if (Number.isFinite(report.colorLimit)) spec.explicitColorLimit = report.colorLimit
  }
  if (report.changes.length) spec.round7Normalization = { changes: [...new Set(report.changes)] }
  report.theory = auditTheoryPlan(spec)
  return report
}

function holdLayerMatch(layer, target) {
  if (!isObj(layer) || target === '') return false
  return String(layer.id ?? '') === target || String(layer.name ?? '') === target
}

function holdLayerOpacity(layer) {
  if (!isObj(layer) || layer.opacity === undefined) return 1
  const n = Number(layer.opacity)
  return Number.isFinite(n) ? n : 1
}

function findHoldLayerAny(layers, target) {
  for (const l of Array.isArray(layers) ? layers : []) {
    if (!isObj(l)) continue
    if (holdLayerMatch(l, target)) return l
    if (l.type === 'group' && Array.isArray(l.layers)) { const f = findHoldLayerAny(l.layers, target); if (f) return f }
  }
  return null
}

function holdFigureList(spec) {
  const figs = []; const poses = isObj(spec?.poses) ? spec.poses : {}
  const walk = (layers, ancestors) => {
    for (let i = 0; i < (Array.isArray(layers) ? layers.length : 0); i++) {
      const l = layers[i]; if (!isObj(l)) continue
      if (l.type === 'group' && Array.isArray(l.layers)) { walk(l.layers, [...ancestors, { layers, index: i, layer: l }]); continue }
      if (l.type !== 'figure') continue
      let hold = l.hold
      if (typeof l.pose === 'string' && isObj(poses[l.pose]) && poses[l.pose].hold !== undefined) hold = poses[l.pose].hold
      else if (isObj(l.pose) && l.pose.hold !== undefined) hold = l.pose.hold
      figs.push({ layer: l, hold: isObj(hold) ? hold : null, hasHold: hold !== undefined, name: String(l.id ?? l.name ?? 'figure'), frames: [...ancestors, { layers, index: i }] })
    }
  }
  walk(spec?.layers, [])
  return figs
}

function resolveHoldTarget(spec, fig, target) {
  for (let d = fig.frames.length - 1; d >= 0; d--) {
    const fr = fig.frames[d]; const later = []; const earlier = []
    for (let j = 0; j < fr.layers.length; j++) {
      const l = fr.layers[j]; if (!holdLayerMatch(l, target)) continue
      if (j > fr.index) later.push(l); else earlier.push(l)
    }
    if (later.length === 1) return { layer: later[0], reason: null }
    if (later.length > 1) return { layer: null, reason: 'target_ambiguous' }
    if (earlier.length) return { layer: null, reason: 'target_before_figure' }
  }
  return { layer: null, reason: findHoldLayerAny(spec?.layers, target) ? 'target_out_of_scope' : 'target_missing' }
}

/** Structural hold analysis: who (figure), target (hold.object), support mode/hands. */
function analyzeHoldPlan(spec, req) {
  const figs = holdFigureList(spec)
  const withHold = figs.filter(f => f.hold !== null)
  const checks = []; const issues = []
  if (!req.requiresHold) return { required: false, figures: figs, withHold, checks, issues }
  if (withHold.length === 0) issues.push('missing-hold')
  if (withHold.length < (req.minHoldFigures || 1)) issues.push('hold-figure-count-below-' + (req.minHoldFigures || 1))
  for (const f of withHold) {
    const h = f.hold; const errs = []
    const c = { figure: f.name, target: String(h.object ?? ''), hands: 0, targetLayer: null, errors: errs }
    const rname = String(f.layer.renderer ?? '').toLowerCase()
    if (!['paint2d', 'painted', 'painted2d', '2dpaint'].includes(rname)) errs.push('hold-renderer-not-paint2d')
    if (f.layer.visible === false || holdLayerOpacity(f.layer) <= 0) errs.push('hold-carrier-invisible')
    for (const fr of f.frames.slice(0, -1)) {
      if (isObj(fr.layer) && (fr.layer.visible === false || holdLayerOpacity(fr.layer) <= 0)) errs.push('hold-container-invisible')
    }
    const targetId = String(h.object ?? '').trim()
    if (!targetId) errs.push('hold-target-missing')
    else {
      const tr = resolveHoldTarget(spec, f, targetId)
      if (tr.reason) errs.push('hold-' + tr.reason.replace(/_/g, '-'))
      else {
        c.targetLayer = String(tr.layer.id ?? tr.layer.name ?? '')
        if (tr.layer.type === 'figure') errs.push('hold-target-not-object')
        if (tr.layer.visible === false) errs.push('hold-target-invisible')
        if (tr.layer.opacity !== undefined && Number.isFinite(Number(tr.layer.opacity)) && Number(tr.layer.opacity) <= 0) errs.push('hold-target-transparent')
      }
    }
    const b = h.bounds
    const bx = (Array.isArray(b) && b.length >= 4 && [0, 1, 2, 3].every(i => Number.isFinite(Number(b[i]))) && Number(b[2]) > Number(b[0]) && Number(b[3]) > Number(b[1]))
      ? [Number(b[0]), Number(b[1]), Number(b[2]), Number(b[3])] : null
    if (!bx) errs.push('hold-invalid-bounds')
    const hands = isObj(h.hands) ? h.hands : {}
    const keys = ['l', 'r'].filter(k => isObj(hands[k]))
    c.hands = keys.length
    if (keys.length === 0) errs.push('hold-missing-hands')
    for (const k of keys) {
      const cfg = hands[k]; const mode = String(cfg.mode ?? 'support_bottom').toLowerCase()
      if (!['support_bottom', 'wrap_corner'].includes(mode)) errs.push('hold-invalid-mode')
      if (cfg.anchor !== undefined) {
        const a = cfg.anchor
        if (!(Array.isArray(a) && a.length >= 2 && Number.isFinite(Number(a[0])) && Number.isFinite(Number(a[1])))) errs.push('hold-invalid-anchor')
        else if (bx) {
          const ax = Number(a[0]), ay = Number(a[1])
          if (ax < bx[0] - .05 || ax > bx[2] + .05 || ay < bx[1] - .05 || ay > bx[3] + .05) errs.push('hold-anchor-outside-bounds')
        }
      }
    }
    if (keys.length && !keys.some(k => String(hands[k].mode ?? 'support_bottom').toLowerCase() === 'support_bottom')) errs.push('hold-missing-bottom-support')
    if (req.holdHandCount && keys.length !== req.holdHandCount) errs.push('hold-hand-count-conflict-expected-' + req.holdHandCount)
    c.errors = [...new Set(errs)]; issues.push(...c.errors); checks.push(c)
  }
  return { required: true, figures: figs, withHold, checks, issues: [...new Set(issues)] }
}

/** Round-10.2 post-plan verification. Only checks requirements derived from the
 * user prompt, never a title keyword list. `checked` means the local preview
 * actually ran; without it the contract cannot be reported as satisfied. */
export function evaluateHumanPlanContract(spec, prompt, { checked = false, connectionRepairs = null, figureReports = null, actualConnections = null, holdOverlays = undefined } = {}) {
  const req = analyzeHumanPlanRequirements(prompt)
  const layers = Array.isArray(spec?.layers) ? spec.layers : []
  const figs = []; const byName = {}
  const walk = (ls) => { for (const l of ls || []) { if (!isObj(l)) continue
    const nm = String(l.name ?? l.id ?? '')
    if (l.type === 'figure') figs.push(nm)
    if ((l.type === 'group' || l.type === 'figure') && nm) byName[nm] = l
    if (l.type === 'group') walk(l.layers) } }
  walk(layers)
  const declared = Array.isArray(spec?.connections) ? spec.connections : (Array.isArray(spec?.contacts) ? spec.contacts : [])
  const issues = []
  const holdInfo = analyzeHoldPlan(spec, req)
  if (req.requiresHold) issues.push(...holdInfo.issues)
  if (req.requiresFigure) {
    if (figs.length === 0) issues.push('missing-figure')
    else if (figs.length < req.minFigures) issues.push('figure-count-below-' + req.minFigures)
  }
  const optsFor = (cat) => (req.contactPartOptions?.[cat] ?? [])
  const allowedContactParts = new Set(Object.values(req.contactPartOptions ?? {}).flat())
  const covered = new Set()
  const validConnections = []
  for (let i = 0; i < declared.length; i++) {
    const c = declared[i]; if (!isObj(c)) continue
    const A = byName[String(c.a ?? '')], B = byName[String(c.b ?? '')]
    if (!A || !B || c.a === c.b) continue
    const ap = String(c.aPart ?? ''), bp = String(c.bPart ?? '')
    const bothFigures = A.type === 'figure' && B.type === 'figure'
    if (bothFigures && (!ap || !bp)) continue
    if (!ap && !bp) continue
    // Both endpoints must be allowed contact parts. An elbow_r→shoulder_l
    // pair must not satisfy a required shoulder→shoulder contact.
    const bothAllowed = allowedContactParts.has(ap) && allowedContactParts.has(bp)
    if (bothAllowed) for (const cat of req.contactParts || []) {
      const oo = optsFor(cat)
      if (oo.includes(ap) || oo.includes(bp)) covered.add(cat)
    }
    validConnections.push({ index: i, a: String(c.a), b: String(c.b), aPart: ap, bPart: bp, bothAllowed })
  }
  if (req.requiresPartContact) for (const cat of req.contactParts || []) if (!covered.has(cat)) issues.push('missing-part-connection:' + cat)
  const structuralMet = issues.length === 0
  const actualIssues = []
  if (checked) {
    if (Array.isArray(figureReports) && req.requiresFigure && figureReports.length < req.minFigures) actualIssues.push('figure-render-count-below-' + req.minFigures)
    const items = Array.isArray(actualConnections) ? actualConnections
      : (connectionRepairs && Array.isArray(connectionRepairs.items) ? connectionRepairs.items : [])
    const okStatus = new Set(['already-connected', 'aligned'])
    for (const cat of (req.requiresPartContact ? req.contactParts || [] : [])) {
      const oo = optsFor(cat)
      const ok = items.some(it => isObj(it) && it.target_scope
        && ((Array.isArray(actualConnections) ? it.connected === true : okStatus.has(it.status)))
        && allowedContactParts.has(String(it.target_scope.a ?? '')) && allowedContactParts.has(String(it.target_scope.b ?? ''))
        && (oo.includes(String(it.target_scope.a ?? '')) || oo.includes(String(it.target_scope.b ?? ''))))
      if (!ok) actualIssues.push('contact-not-verified:' + cat)
    }
  }
  const holdRequired = req.requiresHold === true
  const holdProvided = Array.isArray(holdOverlays)
  const holdEvidence = { required: holdRequired, provided: holdProvided, status: holdRequired ? 'pending' : 'not-required',
    expectedFigures: holdInfo.withHold.map(f => f.name), appliedFigures: [], issues: [] }
  if (holdRequired) {
    if (!holdProvided) {
      actualIssues.push('hold-evidence-pending'); holdEvidence.status = 'pending'; holdEvidence.issues.push('hold-evidence-pending')
    } else {
      const applied = []
      for (const f of holdInfo.withHold) {
        const ok = holdOverlays.some(o => isObj(o) && String(o.figure ?? '') === f.name && o.status === 'applied'
          && Number(o.pixels ?? 0) > 0 && Number(o.alpha_max ?? 1) > 0
          && (o.after === undefined || String(o.after) === String(f.hold?.object ?? '')))
        if (ok) applied.push(f.name)
        else { actualIssues.push('hold-not-verified:' + f.name); holdEvidence.issues.push('hold-not-verified:' + f.name) }
      }
      if (holdInfo.withHold.length === 0) { actualIssues.push('hold-not-verified'); holdEvidence.issues.push('hold-not-verified') }
      holdEvidence.appliedFigures = applied
      holdEvidence.status = actualIssues.some(x => x === 'hold-not-verified' || String(x).startsWith('hold-not-verified:')) ? 'failed' : 'verified'
    }
  }
  const holdPending = holdRequired && holdEvidence.status === 'pending'
  const unverified = !checked && (req.requiresFigure || req.requiresPartContact || req.requiresHold)
  const partName = { chest: 'chest or back' }
  const issueMessages = issues.concat(actualIssues).map(code => {
    if (code === 'missing-figure') return 'A person was requested but the articulated figure layer is missing.'
    if (code.startsWith('figure-count-below-')) return 'Too few figures. Minimum required: ' + code.slice('figure-count-below-'.length)
    if (code.startsWith('figure-render-count-below-')) return 'Too few figures rendered. Minimum required: ' + code.slice('figure-render-count-below-'.length)
    if (code.startsWith('missing-part-connection:')) return 'Missing ' + (partName[code.split(':')[1]] ?? code.split(':')[1]) + ' contact in connections (aPart/bPart).'
    if (code.startsWith('contact-not-verified:')) return (partName[code.split(':')[1]] ?? code.split(':')[1]) + ' contact was not verified after bounded alignment.'
    if (code === 'actual-check-unavailable' || code === 'contract-check-error') return 'Cannot verify the final image.'
    if (code === 'missing-hold') return 'The carrier needs a figure hold specification.'
    if (code.startsWith('hold-figure-count-below-')) return 'Too few carriers. Minimum required: ' + code.slice('hold-figure-count-below-'.length)
    if (code === 'hold-renderer-not-paint2d') return 'A supported grip requires paint2d.'
    if (code === 'hold-carrier-invisible') return 'Carrier hidden or transparent.'
    if (code === 'hold-container-invisible') return 'Carrier parent group hidden.'
    if (code === 'hold-target-missing') return 'hold.object must reference an existing layer or group.'
    if (code === 'hold-target-ambiguous') return 'The held object needs a unique id.'
    if (code === 'hold-target-before-figure') return 'Draw the held object after the figure.'
    if (code === 'hold-target-out-of-scope') return 'The held object must be a later direct layer in the current or parent container.'
    if (code === 'hold-target-not-object') return 'A held object cannot be a figure.'
    if (code === 'hold-target-invisible') return 'The held object is hidden.'
    if (code === 'hold-target-transparent') return 'The held object is transparent.'
    if (code === 'hold-invalid-bounds') return 'Invalid hold.bounds.'
    if (code === 'hold-missing-hands') return 'Missing hold.hands.'
    if (code === 'hold-invalid-mode') return 'Invalid hand mode.'
    if (code === 'hold-invalid-anchor') return 'Invalid hold anchor.'
    if (code === 'hold-anchor-outside-bounds') return 'The hold anchor lies outside the object bounds.'
    if (code === 'hold-missing-bottom-support') return 'Missing support_bottom grip.'
    if (code.startsWith('hold-hand-count-conflict-expected-')) return 'Incorrect hand count in hold.hands (required ' + code.slice('hold-hand-count-conflict-expected-'.length) + ').'
    if (code === 'hold-evidence-pending') return 'Grip planned, awaiting evidence from the rendered image.'
    if (code === 'hold-not-verified') return 'No verified visible grip in the rendered image.'
    if (code.startsWith('hold-not-verified:')) return 'Figure ' + code.slice('hold-not-verified:'.length) + ' has no verified visible grip.'
    return code
  })
  if (unverified) issueMessages.push('Final image checks have not run. Result unverified.')
  return {
    version: PLAN_STRUCTURE_VERSION, required: req.requiresFigure || req.requiresPartContact || req.requiresHold,
    requirements: { requiresFigure: req.requiresFigure, minFigures: req.minFigures, requiresPartContact: req.requiresPartContact,
      contactParts: req.contactParts, evidence: req.evidence, contactEvidence: req.contactEvidence,
      requiresHold: req.requiresHold, minHoldFigures: req.minHoldFigures, holdHandCount: req.holdHandCount,
      holdHandCounts: req.holdHandCounts, holdTargets: req.holdTargets, holdPhrases: req.holdPhrases, holds: req.holds },
    found: { figures: figs.length, figureNames: figs, connectionsDeclared: declared.length,
      validConnections: validConnections.length, figuresRendered: Array.isArray(figureReports) ? figureReports.length : null,
      holdFigures: holdInfo.withHold.map(f => f.name) },
    structuralMet, actualChecked: checked && !holdPending, satisfied: structuralMet && actualIssues.length === 0 && !unverified && !holdPending,
    issues: issues.concat(actualIssues), issueMessages,
    holdEvidence, holdChecks: holdInfo.checks,
    ...(Array.isArray(actualConnections) ? { actualConnections } : {}),
  }
}

/** A small compact structure plan derived from groups (not another LLM call). */
export function compileScenePlan(spec) {
  const gs = []
  for (const [i, l] of (spec.layers ?? []).entries()) if (isObj(l) && l.type === 'group') gs.push({
    order: i, name: l.name ?? l.id ?? 'group', role: l.target?.priority ?? null, hasTarget: isObj(l.target),
    hasClip: l.clip !== undefined, hasShadow: l.groundShadow !== undefined,
  })
  return { focus: gs.filter((g) => g.role === 'primary').map((g) => g.name), groups: gs,
           explicitColorLimit: spec.explicitColorLimit ?? null, view: 'fit', plan: 'group-compiled-v1' }
}

export const PLAN_LAYER_TYPES = new Set(['gradient', 'radial', 'solid', 'field', 'sdf', 'path', 'stars', 'text', 'blur', 'raycast3d', 'group', 'figure'])
const MAX_PLANNED_LAYER_NODES = 160

/** Called on a NEW plan immediately before normalizeGvl.  Only one exact repair
 * is allowed: a top-level container object with a non-empty `layers` array but
 * no `type` is unambiguously a group.  Damaged items, unknown types, ambiguous
 * mixed shapes, >160 total layers and nested groups are still rejected. */
export function repairPlannedContainers(raw) {
  if (!isObj(raw) || !Array.isArray(raw.layers)) return { spec: raw, repairs: [] }
  const spec = JSON.parse(JSON.stringify(raw)); const repairs = []; let nodes = 0
  const bad = (msg) => { const e = new Error(msg); e.code = 'BAD_GVL'; throw e }
  const visit = (o, path, depth) => {
    if (!isObj(o)) bad(path + ': layer must be an object')
    const hasType = typeof o.type === 'string' && o.type !== ''
    if (!hasType) {
      if (!Array.isArray(o.layers) || o.layers.length === 0) bad(path + ': layer is missing type and is not a valid container')
      if (depth > 0) bad(path + ': nested typeless container is ambiguous/deep')
      for (const k of ['sdf', 'field', 'color', 'colors', 'stops', 'shape']) if (k in o) bad(path + ': ambiguous container with shape fields')
      o.type = 'group'; repairs.push({ path, repaired: 'group', original: 'missing' })
    }
    if (typeof o.type !== 'string' || !PLAN_LAYER_TYPES.has(o.type)) bad(path + ': unknown or ambiguous layer type')
    nodes += 1
    if (nodes > MAX_PLANNED_LAYER_NODES) bad('total planned layer nodes exceed ' + MAX_PLANNED_LAYER_NODES)
    if (o.type === 'group') {
      if (depth >= 1) bad(path + ': nested group is not supported (deep nesting)')
      if (!Array.isArray(o.layers) || o.layers.length === 0) bad(path + ': group needs non-empty layers')
      for (let i = 0; i < o.layers.length; i++) visit(o.layers[i], path + '.layers[' + i + ']', depth + 1)
    } else if (Array.isArray(o.layers)) {
      bad(path + ': non-group layer with layers is ambiguous')
    }
  }
  for (let i = 0; i < spec.layers.length; i++) visit(spec.layers[i], 'layers[' + i + ']', 0)
  return { spec, repairs }
}
