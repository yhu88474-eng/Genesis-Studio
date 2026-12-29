/** Round-9 theory kernel: compact planning reminders + a pure structural audit.
 * No rendering, no network, no model call.  These are general art laws, not
 * object/style templates.  A warning is a design check, not an aesthetic oracle. */
export const ART_CURRICULUM_VERSION = 'round9-v1'
export const NINE_LESSON_HINTS = Object.freeze([
  '1 Perspective. Choose one camera and horizon. Parallel lines with depth converge to a shared vanishing point, while those parallel to the picture plane stay parallel. Only horizontal directions vanish on the horizon. Respect tilt, roll, depth, overlap and consistent stylization.',
  '2 Form. Block out masses, axes, sections and plane changes. Join volumes with overlap or shared anchors. Turn ellipses with their axes. Group related parts.',
  '3 Anatomy. Start from spine, shoulder girdle, pelvis and articulated limbs. Adults average roughly 7.5 heads, children 5 to 6. Account for foreshortening. Use shared joints and figure IK. Shorten biceps on flexion.',
  '4 Value. Under one key light, opaque diffuse surfaces facing away receive ambient and reflected light. Align shadows, deepen contact and vary softness with apparent source size. Multiple sources, specular highlights and transmission alter the result.',
  '5 Color. Mix light additively and pigments subtractively. Tint highlights with the source, shadows with the environment and preserve local color in midtones. Use complementary accents sparingly and honor palette limits.',
  '6 Composition. Use one primary focus, secondary shapes and deliberate negative space. Direct attention with contrast, area, isolation and direction. Select a radial, centered or diagonal design for the story.',
  '7 Materials. Roughness broadens highlights. Dielectrics have near-neutral reflections, metals tinted reflectance. Show transmission and refraction through glass. Scale textures with form.',
  '8 Motion. Check mass over support in static poses. Consider momentum and changing contact during motion. Airborne poses follow ballistic arcs and landing timing without ground contact. Verify grips while hands support objects.',
  '9 Story. Pick one intention, obstacle and moment. Guide the eye with gaze, gesture and occlusion. Stylize proportion, edges and palette consistently across subjects.',
])
function isObj(v){ return v!==null && typeof v==='object' && !Array.isArray(v) }
function number(v){ return typeof v==='number' && Number.isFinite(v) ? v : null }

/** Pure audit used after normalizeSceneSpec and before any render.  It does not
 * change the plan and never invokes an LLM.  Existing legacy GVLs without art
 * and with no priority are left without warnings. */
export function auditTheoryPlan(spec) {
  const warnings=[]; const checks=[]; const layers=Array.isArray(spec?.layers)?spec.layers:[]
  const groups=layers.filter((l)=>isObj(l)&&l.type==='group')
  const primary=groups.filter((g)=>isObj(g.target)&&g.target.priority==='primary').map((g)=>g.name??g.id??'group')
  checks.push('focus:single-primary')
  if(primary.length>1) warnings.push({lesson:6,code:'FOCUS_MULTIPLE_PRIMARY',message:'multiple primary groups compete: '+primary.join(', ')})
  const art=isObj(spec?.art)?spec.art:null
  if(art) {
    checks.push('art:ranges')
    const light=isObj(art.light)?art.light:null, ambient=isObj(art.ambient)?art.ambient:null, haze=isObj(art.haze)?art.haze:null, focus=isObj(art.focus)?art.focus:null
    if(light && number(light.strength)!==null && (light.strength<0||light.strength>.5)) warnings.push({lesson:4,code:'ART_LIGHT_STRENGTH',message:'light.strength outside 0..0.5'})
    if(ambient && number(ambient.strength)!==null && (ambient.strength<0||ambient.strength>.5)) warnings.push({lesson:4,code:'ART_AMBIENT_STRENGTH',message:'ambient.strength outside 0..0.5'})
    if(haze) {
      if(number(haze.amount)!==null && (haze.amount<0||haze.amount>.5)) warnings.push({lesson:4,code:'ART_HAZE_AMOUNT',message:'haze.amount outside 0..0.5'})
      if(number(haze.horizon)!==null && (haze.horizon<0||haze.horizon>1)) warnings.push({lesson:1,code:'ART_HAZE_HORIZON',message:'haze.horizon outside 0..1'})
      if(number(haze.band)!==null && haze.band<=0) warnings.push({lesson:1,code:'ART_HAZE_BAND',message:'haze.band must be >0'})
    }
    if(focus) {
      const c=focus.center
      if(Array.isArray(c) && (c.length!==2||c.some((x)=>number(x)===null||x<0||x>1))) warnings.push({lesson:6,code:'ART_FOCUS_CENTER',message:'focus.center must be [u,v] in 0..1'})
      if(number(focus.amount)!==null && (focus.amount<0||focus.amount>1)) warnings.push({lesson:6,code:'ART_FOCUS_AMOUNT',message:'focus.amount outside 0..1'})
      const inn=number(focus.inner), out=number(focus.outer)
      if(inn!==null&&out!==null&&inn>=out) warnings.push({lesson:6,code:'ART_FOCUS_ORDER',message:'focus.inner must be < focus.outer'})
    }
  }
  if(Array.isArray(spec?.connections)) {
    checks.push('connections:targets')
    const names=new Set(groups.map((g)=>String(g.name??g.id??'')))
    for(const c of spec.connections) if(isObj(c) && (!names.has(String(c.a??''))||!names.has(String(c.b??'')))) warnings.push({lesson:2,code:'CONTACT_TARGET_MISSING',message:'contact references missing group: '+String(c.a)+'/'+String(c.b)})
  }
  return {version:ART_CURRICULUM_VERSION,warnings,checks,primaryCount:primary.length}
}
