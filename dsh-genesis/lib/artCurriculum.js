/** Round-9 theory kernel: compact planning reminders + a pure structural audit.
 * No rendering, no network, no model call.  These are general art laws, not
 * object/style templates.  A warning is a design check, not an aesthetic oracle. */
export const ART_CURRICULUM_VERSION = 'round9-v1'
export const NINE_LESSON_HINTS = Object.freeze([
  '1 透视：先视点/视平线/消失点；同向平行线在Dz≠0时共VP，平行画面则仍平行；水平方向Dy=0的VP才在视平线，斜向落更高/低消失线，俯仰/滚转移动消失线；近大远小/遮挡按同一相机；风格化畸变须全图一致。',
  '2 形体：体块→轴→截面→转折；穿插/连接要有体积重叠或共享锚；椭圆截面随轴倾转，不总水平；同一物体拆成同组部件。',
  '3 解剖：先脊柱/肩带/骨盆/关节链；7.5头身是成人近似、儿童约5–6；透视缩短不能按屏长当真实；同关节共享anchor；人物姿势优先用 figure 骨架/IK 层；屈肘时前侧肱二头肌缩短。',
  '4 明暗：单主光+不透明漫反射时，n·l≤0只受环境/反光、投影同向、接触处通常最深、反光弱于主光；多光源/镜面/透射可反例，硬软看光源大小，反光可局部更亮。',
  '5 颜色：光色是加色、颜料是减色（反射通道相乘）；高光偏光色、暗部偏环境、固有色留中间；互补色只做小面积；限色请求优先。',
  '6 构图：一个primary+次/留白；吸引权重来自对比/面积/孤立/方向，不是三分点；留白是负形；径向/中心/对角按意图选，不把规则当定律。',
  '7 材质：粗糙度展宽并摊低高光；电介质高光近白，金属F0带固有色；玻璃走透射/折射；纹理尺度随形；别用满屏噪点代替质感。',
  '8 运动：静态/持续支撑期用支撑域+重心，接触动态可看ZMP/角动量；腾空期没有支撑，用抛物线轨迹、落点和落地时序，不能套静力支撑条件；接触期连接/握持，腾空不画接地。',
  '9 叙事：一句意图+一个障碍+一个瞬间；视线/手势/遮挡只形成一条主引导；风格化=跨题材一致的比例/边缘/色排取舍，不是加材质或堆道具。',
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
