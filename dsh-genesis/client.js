/**
 * Genesis Studio client module.
 *
 * It registers a sidebar entry and a full-page main slot. React comes from
 * the browser module table; every color is a host theme token; all data goes
 * through the authenticated same-origin route `/api/genesis`.
 */
window.__ModuleLoader__.load({
  id: 'dsh-genesis',
  factory(require) {
    const React = require('react')
    const { useEffect, useMemo, useRef, useState } = React
    const h = React.createElement

    const NS = 'genesis'
    const ROUTE = '/api/genesis'
    const VOICE_PROVIDER = 'sensevoice-local'
    const VOICE_LANGUAGE = 'zh'
    let voiceOwnerCtx = null

    const en = {
      _lang: 'en',
      nav: 'Genesis Studio',
      loading: 'Opening Genesis Studio…',
      retry: 'Retry',
      'app.eyebrow': 'DEEPSEEK HARNESS · GENERATIVE VISUAL LAB',
      'app.title': 'Genesis Studio',
      'app.subtitle': 'Describe an image. DeepSeek writes GVL; our own numpy + Pillow engine renders it locally.',
      'badge.gvl': 'GVL 1.0',
      'badge.engine': 'numpy + Pillow · local render',
      'badge.engineOff': 'Renderer unavailable',
      'badge.planner': 'Planner: {model}',
      'badge.noLlm': 'No LLM service',
      'notice.llmOff': 'No LLM service is available, so prompt planning is off. Presets and hand-edited GVL still render locally.',
      'notice.engineOff': 'The Python renderer is not ready ({probe}). Check the runtime path or the plugin config; rendering would fail with a clear error.',
      'notice.stateCorrupt': 'The saved history could not be read, so the studio started with empty history. The old file was kept as {file}.',
      'notice.planned': 'Planned and rendered in {seconds}s.',
      'notice.plannedDraft': 'Plan finished. Rendering locally next — no second model call.',
      'notice.cancelled': 'Cancelled. No automatic retry was made.',
      'notice.presetLoaded': 'Loaded the “{label}” preset ({width}×{height}, {layers} layers).',
      'notice.rated': 'Rating saved.',
      'notice.favorited': 'Favourite updated.',
      'notice.deleted': 'Record deleted.',
      'notice.rolledBack': 'Rolled back to v{n} and re-rendered.',
      'notice.saved': 'Rendered in {seconds}s.',
      'compose.title': '1 · Describe the picture',
      'compose.subtitle': 'DeepSeek plans a GVL scene from your description, then genesis_engine renders it. One render at a time.',
      'compose.promptLabel': 'Image description',
      'compose.promptPlaceholder': 'e.g. a quiet snowy lake at dawn, layered mountain silhouettes, warm light on the horizon, deep blue shadows…',
      'compose.promptCounter': '{count} / {max}',
      'compose.sizeLabel': 'Frame',
      'compose.size.horizontal': 'Wide 960×540',
      'compose.size.square': 'Square 960×960',
      'compose.size.compact': 'Small 800×450',
      'compose.width': 'Width',
      'compose.height': 'Height',
      'compose.seed': 'Seed',
      'compose.seedLock': 'Lock seed (manual edits lock it)',
      'compose.ss': 'Quality (supersample)',
      'compose.ssHint': '2× renders larger, then downsamples — slower, smoother.',
      'compose.ss1': '1× — fast draft',
      'compose.ss2': '2× — standard',
      'compose.sizeHint': 'Width, height, seed and supersample override the values inside the GVL when rendering.',
      'compose.style': 'Render style (subject-independent)',
      'compose.styleHint': 'Applied after the scene is drawn. It changes hatching, washes, paper layers or the pixel grid — not the composition.',
      'compose.creation': 'Creation mode (new works default to 2D painting)',
      'compose.creation.paint2d': '2D painting (default)',
      'compose.creation.assist3d': '3D-assisted painting',
      'compose.creation.render3d': '3D render',
      'compose.creationHint': '2D painting draws everything with 2D marks. 3D-assisted uses Blender only as pose/silhouette/light reference then repaints in 2D. 3D render keeps 3D figures; the background remains 2D and is labelled. Switch mode and press Render current GVL to rereender.',
      'preview.creationMode': 'Creation mode: {mode}',
      'preview.referenceHit': 'hit: {tags}',
      'preview.referenceFallback': 'generic fallback (no topic hit)',
      'preview.referenceGaps': 'No topic hit (generic method used): {kinds}',
      'compose.fit': 'Aspect-safe fit',
      'compose.fitOn': 'Fit on — keep proportions, letterbox, never crop',
      'compose.fitOff': 'Fit off — old behaviour (may stretch/crop)',
      'compose.experience': 'Reference experience',
      'compose.experienceOn': 'Experience on — use up to 3 verified tips',
      'compose.experienceOff': 'Experience off — baseline prompt only',
      'compose.experienceHint': 'Whitelisted text tips from our own works/verified algorithms (palette, composition, technique). No images, paths or private history are sent; this is prompt context, not weight training.',
      'studio.title': 'Studio',
      'studio.promptPlaceholder': 'What shall we paint? Try “画一幅山”…',
      'studio.generate': 'Generate',
      'studio.generating': 'Generating…',
      'studio.style': 'Style',
      'studio.aspect': 'Frame',
      'studio.wide': 'Landscape',
      'studio.square': 'Square',
      'studio.tall': 'Portrait',
      'studio.save': 'Save',
      'studio.history': 'History',
      'studio.advanced': 'Advanced & details',
      'studio.exampleLabel': 'Example — not your generation yet',
      'studio.empty': 'Your picture will appear here.',
      'studio.subtitle': 'Make the scene in your head visible.',
      'compose.plan': 'Plan & render',
      'compose.planning': 'Planning & rendering…',
      'compose.planHint': 'Plans with the current DeepSeek account model ({model}) through ctx.llm.stream, then renders locally.',
      'compose.render': 'Render current GVL',
      'compose.rendering': 'Rendering…',
      'compose.renderHint': 'Renders the JSON in the editor locally. No external image AI is called.',
      'compose.busy': '{elapsed}s elapsed',
      'presets.title': 'Or start from a verified preset',
      'presets.subtitle': 'Eight Phase 4 scenes. Clicking loads the scene GVL into the editor; nothing is sent to a model.',
      'presets.unavailable': 'No preset scene files were found under project-genesis/experiments/phase4.',
      'presets.layers': '{n} layers',
      'editor.title': '2 · GVL editor',
      'editor.subtitle': 'Edit the scene JSON directly. Rendering saves a new revision when the spec changes.',
      'editor.placeholder': 'Paste or load a GVL 1.0 JSON object here…',
      'editor.format': 'Format',
      'editor.restore': 'Restore from record',
      'editor.valid': 'Valid JSON · {width}×{height} · {layers} layers',
      'editor.invalid': 'Invalid JSON: {message}',
      'editor.hint': 'seed, width, height and supersample above are applied on render.',
      'preview.title': 'Preview',
      'preview.emptyTitle': 'Nothing rendered yet',
      'preview.emptyBody': 'Type a description and press “Plan & render”, or load a preset and press “Render current GVL”.',
      'preview.workingPlan': 'DeepSeek is planning the GVL scene…',
      'preview.workingPlanSub': 'The local engine renders it next. Usually 10–60 s.',
      'preview.workingRender': 'genesis_engine is rendering locally…',
      'preview.workingRenderSub': 'Long scenes can take up to 2 minutes; the exact time is recorded afterwards.',
      'preview.workingReplan': 'DeepSeek is re-planning this record and rendering…',
      'preview.workingReplanSub': 'This record had no GVL. A fresh plan will be rendered locally next.',
      'preview.imageAlt': 'Genesis render: {prompt}',
      'preview.stale': 'This attempt failed; the picture below is from the last successful render.',
      'preview.meta': '{width}×{height} · seed {seed} · {ss}× supersample',
      'preview.seconds': 'Render time: {seconds}s',
      'preview.planModel': 'Planner: {model} · {seconds}s',
      'preview.tokens': 'Planner tokens: {input} in / {output} out / {total} total',
      'preview.noUsage': 'Token usage not reported',
      'preview.draftTitle': 'Planning finished — draft only, not rendered yet.',
      'preview.draftBody': 'Edit the GVL below if needed, then click “Render current GVL”. No new model call will be made.',
      'preview.styleLabel': 'Render style: {style}',
      'preview.references': 'Reference experience used (max 3)',
      'preview.noReferences': 'Reference experience: off / none used — baseline prompt.',
      'preview.referenceItem': '[{kind}] {title} · {id}',
      'preview.reasoning': '{n} reasoning chars',
      'preview.suggestionApplied': 'Auto suggestion applied: {n} suspicious post value(s) corrected; the original plan version is kept — restore it to undo.',
      'preview.structureUnmet': 'Structure not met: {issues}. No automatic retry or extra model call was made.',
      'preview.manual': 'Not planned by a model — preset or manual GVL.',
      'preview.created': 'Created {date}',
      'preview.updated': 'Updated {date}',
      'preview.errorStage': 'Failed at stage: {stage}',
      'preview.imageFailed': 'Image failed to load',
      'stage.plan': 'planner',
      'stage.validate': 'GVL validation',
      'stage.render': 'local render',
      'actions.favorite': 'Favourite',
      'actions.unfavorite': 'Remove favourite',
      'actions.rerender': 'Re-render locally (same GVL + seed)',
      'actions.retryRender': 'Re-render locally (no model call)',
      'actions.retryPlanCost': 'Re-plan with DeepSeek (uses quota)',
      'actions.retryPlanConfirm': 'This will call DeepSeek again for planning and may consume quota. Continue?',
      'actions.legacyPaidConfirm': 'This scene used to be generated for free by the local landscape route. The new scope would use DeepSeek planning (uses quota). Continue? Cancel makes zero model calls.',
      'actions.cancel': 'Cancel',
      'actions.retry': 'Retry',
      'actions.retryPlan': 'Retry planning',
      'actions.delete': 'Delete',
      'actions.deleteConfirm': 'Delete this record and its PNG? This cannot be undone.',
      'actions.exportPng': 'Export PNG',
      'actions.exportGvl': 'Export GVL',
      'actions.rollbackConfirm': 'Restore v{n} and re-render? The current GVL stays in the revision list.',
      'rating.title': 'Rating',
      'rating.hint': '0–100, saved per record. It does not affect generation.',
      'rating.save': 'Save rating',
      'rating.invalid': 'Rating must be a whole number from 0 to 100.',
      'versions.title': 'Revisions',
      'versions.hint': 'Every changed GVL is kept. Restoring a revision re-renders the saved spec.',
      'versions.current': 'current',
      'versions.restore': 'Restore & re-render',
      'versions.reason.initial': 'first render',
      'versions.reason.preset': 'preset loaded',
      'versions.reason.plan': 'planned by model',
      'versions.reason.edit': 'edited',
      'versions.reason.rollback': 'rollback → v{n}',
      'versions.reason.retry': 'retry',
      'versions.reason.suggestion': 'auto suggestion applied',
      'versions.meta': '{width}×{height} · {layers} layers · {date}',
      'history.title': 'History',
      'history.count': '{count} records',
      'history.emptyTitle': 'No history yet',
      'history.emptyBody': 'Finished renders, failed attempts and their revisions appear here.',
      'history.failed': 'failed',
      'history.done': 'done',
      'history.rating': 'score {value}',
      'history.error': 'Failed: {message}',
      'error.prefix': 'Something went wrong: {message}',
      'error.promptRequired': 'Please describe the image first.',
      'error.promptTooLong': 'The description is too long ({count}/{max} characters).',
      'error.editorJson': 'The editor does not contain valid JSON: {message}',
      'error.seed': 'seed must be a whole number from 0 to 2147483647.',
      'error.size': 'Width and height must be whole numbers from 64 to 1536.',
      'error.ss': 'Quality (supersample) must be 1 or 2.',
      'footer.unimplementedTitle': 'Not implemented in this version',
      'footer.unimplemented': 'Pixel-level inpainting · intelligent recomposition for a new aspect ratio · pausing / resuming a render · batch generation. The width and height fields only change the canvas size; they do not re-compose the scene.',
      'footer.cost': 'Only planner tokens and render seconds are recorded. No cost is invented; DeepSeek account usage is shown by the account panel.',
      'footer.data': 'Data: {dir}',
    }

    const zh = {
      _lang: 'zh',
      nav: 'Genesis 画室',
      loading: '正在打开 Genesis Studio…',
      retry: '重试',
      'app.eyebrow': 'DEEPSEEK HARNESS · GENERATIVE VISUAL LAB',
      'app.title': 'Genesis Studio',
      'app.subtitle': '写下画面，DeepSeek 规划 GVL，自研 numpy + Pillow 引擎在本机真实渲染。',
      'badge.gvl': 'GVL 1.0',
      'badge.engine': 'numpy + Pillow · 本地渲染',
      'badge.engineOff': '渲染器不可用',
      'badge.planner': '规划：{model}',
      'badge.noLlm': '无 LLM 服务',
      'notice.llmOff': '当前没有可用的 LLM 服务，自然语言规划已关闭；预设与手写 GVL 仍可本地渲染。',
      'notice.engineOff': 'Python 渲染器未就绪（{probe}）。请检查运行时路径或插件配置；渲染会给出明确错误。',
      'notice.stateCorrupt': '历史状态读取失败，已用空历史启动；旧文件保留为 {file}。',
      'notice.planned': '已规划并在 {seconds} 秒内渲染完成。',
      'notice.plannedDraft': '规划完成；马上在本机渲染（不会再次调用模型）。',
      'notice.cancelled': '已取消；没有自动重试。',
      'notice.presetLoaded': '已载入「{label}」预设（{width}×{height}，{layers} 层）。',
      'notice.rated': '评分已保存。',
      'notice.favorited': '收藏已更新。',
      'notice.deleted': '记录已删除。',
      'notice.rolledBack': '已回滚到 v{n} 并重新渲染。',
      'notice.saved': '渲染完成，用时 {seconds} 秒。',
      'compose.title': '1 · 描述画面',
      'compose.subtitle': 'DeepSeek 先把描述规划成 GVL 场景，再由 genesis_engine 本地渲染。同一时间只渲染一张。',
      'compose.promptLabel': '画面描述',
      'compose.promptPlaceholder': '例如：清晨安静的雪湖，层叠的山影，地平线上一抹暖光，深蓝的阴影……',
      'compose.promptCounter': '{count} / {max}',
      'compose.sizeLabel': '画幅',
      'compose.size.horizontal': '横 960×540',
      'compose.size.square': '方 960×960',
      'compose.size.compact': '小 800×450',
      'compose.width': '宽',
      'compose.height': '高',
      'compose.seed': 'seed',
      'compose.seedLock': '锁定 seed（手改即锁定）',
      'compose.ss': '质量（supersample）',
      'compose.ssHint': '2× 先放大渲染再缩小——更慢、更细腻。',
      'compose.ss1': '1× — 快速草稿',
      'compose.ss2': '2× — 标准',
      'compose.sizeHint': '渲染时，宽、高、seed、supersample 会覆盖 GVL 里的对应值。',
      'compose.style': '渲染画风（独立于题材）',
      'compose.styleHint': '在场景画完后应用：改变排线、晕染、纸层或像素网格，不改构图。',
      'compose.creation': '创作模式（新作默认二维绘画）',
      'compose.creation.paint2d': '二维绘画（默认）',
      'compose.creation.assist3d': '三维辅助绘画',
      'compose.creation.render3d': '三维渲染',
      'compose.creationHint': '二维绘画：全部用二维笔触绘制；三维辅助绘画：Blender只作姿态/轮廓/明暗参考，最终二维重绘；三维渲染：人物3D，背景仍二维并明确标注。切换模式后点“渲染当前GVL”重渲。',
      'preview.creationMode': '创作模式：{mode}',
      'preview.referenceHit': '命中：{tags}',
      'preview.referenceFallback': '通用兜底（未命中题材）',
      'preview.referenceGaps': '未命中的类别（使用通用方法）：{kinds}',
      'compose.fit': '等比适配',
      'compose.fitOn': '开 — 保持比例、留边、不裁切',
      'compose.fitOff': '关 — 旧行为（可能拉伸/裁切）',
      'compose.experience': '参考经验',
      'compose.experienceOn': '开 — 最多取 3 条已核实经验',
      'compose.experienceOff': '关 — 仅基线提示词',
      'compose.experienceHint': '只从自创作品/已核实技法里选文字提示（调色、构图、技法）；不传图片、路径或私人历史；这是提示上下文，不是改权重。',
      'studio.title': '画室',
      'studio.promptPlaceholder': '画什么？试试「画一幅山」…',
      'studio.generate': '生成',
      'studio.generating': '生成中…',
      'studio.style': '画风',
      'studio.aspect': '比例',
      'studio.wide': '横',
      'studio.square': '方',
      'studio.tall': '竖',
      'studio.save': '保存',
      'studio.history': '历史',
      'studio.advanced': '高级设置与详情',
      'studio.exampleLabel': '示例 · 还不是你的作品',
      'studio.empty': '你的画会出现在这里。',
      'studio.subtitle': '把脑海里的一幕，画成一张图。',
      'compose.plan': '规划并渲染',
      'compose.planning': '正在规划并渲染…',
      'compose.planHint': '通过 ctx.llm.stream 调用当前 DeepSeek 账号模型（{model}）规划，再本地渲染。',
      'compose.render': '渲染当前 GVL',
      'compose.rendering': '正在渲染…',
      'compose.renderHint': '渲染编辑器里的 JSON。全程在本机完成，不调用外部图像 AI。',
      'compose.busy': '已用 {elapsed} 秒',
      'presets.title': '或从已验证的预设开始',
      'presets.subtitle': '8 个 Phase 4 场景。点击只把场景 GVL 载入编辑器，不会调用模型。',
      'presets.unavailable': '在 project-genesis/experiments/phase4 下没有找到预设场景文件。',
      'presets.layers': '{n} 层',
      'editor.title': '2 · GVL 编辑器',
      'editor.subtitle': '直接编辑场景 JSON。规格发生变化时，渲染会保存一个新版本。',
      'editor.placeholder': '在这里粘贴或载入一个 GVL 1.0 JSON 对象…',
      'editor.format': '格式化',
      'editor.restore': '从记录还原',
      'editor.valid': 'JSON 有效 · {width}×{height} · {layers} 层',
      'editor.invalid': 'JSON 无效：{message}',
      'editor.hint': '上方的 seed、宽、高、supersample 会在渲染时生效。',
      'preview.title': '预览',
      'preview.emptyTitle': '还没有渲染结果',
      'preview.emptyBody': '写下描述并点「规划并渲染」，或载入预设后点「渲染当前 GVL」。',
      'preview.workingPlan': 'DeepSeek 正在规划 GVL 场景…',
      'preview.workingPlanSub': '随后由本地引擎渲染；通常需要 10–60 秒。',
      'preview.workingRender': 'genesis_engine 正在本地渲染…',
      'preview.workingRenderSub': '复杂场景最长可能需要 2 分钟；完成后会记录精确秒数。',
      'preview.workingReplan': 'DeepSeek 正在重新规划并渲染这条记录…',
      'preview.workingReplanSub': '这条记录此前没有 GVL；重新规划后会立即在本地渲染。',
      'preview.imageAlt': 'Genesis 渲染图：{prompt}',
      'preview.stale': '这次渲染失败了；下方图片来自上一次成功的渲染。',
      'preview.meta': '{width}×{height} · seed {seed} · {ss}× supersample',
      'preview.seconds': '渲染秒数：{seconds}s',
      'preview.planModel': '规划：{model} · {seconds}s',
      'preview.tokens': '规划 token：输入 {input} / 输出 {output} / 合计 {total}',
      'preview.noUsage': '模型未返回 token usage',
      'preview.draftTitle': '规划完成——只是草稿，尚未渲染。',
      'preview.draftBody': '如需修改，编辑下方 GVL 后点「渲染当前 GVL」；不会再次调用模型。',
      'preview.styleLabel': '渲染画风：{style}',
      'preview.references': '使用的参考经验（最多 3 条）',
      'preview.noReferences': '参考经验：关闭 / 未使用 — 基线提示词。',
      'preview.referenceItem': '[{kind}] {title} · {id}',
      'preview.reasoning': '推理 {n} 字',
      'preview.suggestionApplied': '已应用自动建议：修正 {n} 个可疑后处理值；原规划版本保留在版本列表，可回滚撤销。',
      'preview.structureUnmet': '结构未满足：{issues}。未自动重试或额外调用模型。',
      'preview.manual': '未使用模型规划——预设或手动 GVL。',
      'preview.created': '创建于 {date}',
      'preview.updated': '更新于 {date}',
      'preview.errorStage': '失败阶段：{stage}',
      'preview.imageFailed': '图片加载失败',
      'stage.plan': '规划阶段',
      'stage.validate': 'GVL 校验',
      'stage.render': '本地渲染',
      'actions.favorite': '收藏',
      'actions.unfavorite': '取消收藏',
      'actions.rerender': '本机重渲（同 GVL + seed）',
      'actions.retryRender': '本机重渲（不调用模型）',
      'actions.retryPlanCost': '重新调用 DeepSeek 规划（消耗额度）',
      'actions.retryPlanConfirm': '这会再次调用 DeepSeek 规划，可能消耗额度。继续？',
      'actions.legacyPaidConfirm': '这句画面以前可以由本地风景路线免费生成，但新内容范围会改用 DeepSeek 规划（会消耗额度）。确认继续？点“取消”不会调用模型。',
      'actions.cancel': '取消',
      'actions.retry': '重试',
      'actions.retryPlan': '重试规划',
      'actions.delete': '删除',
      'actions.deleteConfirm': '删除这条记录及其 PNG？此操作不可撤销。',
      'actions.exportPng': '导出 PNG',
      'actions.exportGvl': '导出 GVL',
      'actions.rollbackConfirm': '回滚到 v{n} 并重新渲染？当前 GVL 仍保留在版本列表中。',
      'rating.title': '评分',
      'rating.hint': '0–100，按记录保存，不影响生成。',
      'rating.save': '保存评分',
      'rating.invalid': '评分必须是 0 到 100 的整数。',
      'versions.title': '版本',
      'versions.hint': '每次 GVL 变化都会留存。回滚会用已保存的规格重新渲染。',
      'versions.current': '当前',
      'versions.restore': '回滚并重新渲染',
      'versions.reason.initial': '首次渲染',
      'versions.reason.preset': '载入预设',
      'versions.reason.plan': '模型规划',
      'versions.reason.edit': '编辑',
      'versions.reason.rollback': '回滚 → v{n}',
      'versions.reason.retry': '重试',
      'versions.reason.suggestion': '应用自动建议',
      'versions.meta': '{width}×{height} · {layers} 层 · {date}',
      'history.title': '历史',
      'history.count': '{count} 条记录',
      'history.emptyTitle': '还没有历史',
      'history.emptyBody': '完成的渲染、失败的尝试及其版本会出现在这里。',
      'history.failed': '失败',
      'history.done': '完成',
      'history.rating': '评分 {value}',
      'history.error': '失败：{message}',
      'error.prefix': '出了点问题：{message}',
      'error.promptRequired': '请先填写画面描述。',
      'error.promptTooLong': '画面描述过长（{count}/{max} 字符）。',
      'error.editorJson': '编辑器里的内容不是合法 JSON：{message}',
      'error.seed': 'seed 必须是 0 到 2147483647 的整数。',
      'error.size': '宽和高必须是 64 到 1536 的整数。',
      'error.ss': '质量（supersample）只能是 1 或 2。',
      'footer.unimplementedTitle': '本版本未实现',
      'footer.unimplemented': '像素级局部重绘（inpainting）· 任意宽高比的智能重构图 · 渲染暂停/续跑 · 批量生成。宽/高只改变画布尺寸，不会自动重新构图。',
      'footer.cost': '只记录规划 token 与渲染秒数，不估算费用；DeepSeek 账号用量以账户面板为准。',
      'footer.data': '数据目录：{dir}',
    }

    const CSS = `
.gs_page {
  box-sizing: border-box; width: 100%; height: 100%; overflow-x: hidden; overflow-y: auto;
  padding: calc(24px + var(--dsh-frame-top-clearance, 0px)) 24px 40px calc(24px + var(--dsh-frame-leading-clearance, 0px));
  background: var(--dsw-alias-bg-base); color: var(--dsw-alias-label-primary);
  font-family: inherit; font-size: 13px; line-height: 1.55; color-scheme: light;
}
body[data-ds-dark-theme] .gs_page { color-scheme: dark; }
.gs_page *, .gs_page *::before, .gs_page *::after { box-sizing: border-box; }
.gs_shell { max-width: 1280px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.gs_header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; padding-bottom: 14px; border-bottom: 1px solid var(--dsw-alias-border-l1); }
.gs_brand { display: flex; align-items: center; gap: 13px; min-width: 0; }
.gs_markBox { width: 46px; height: 46px; flex: none; display: grid; place-items: center; border-radius: 14px; background: var(--dsw-alias-bg-layer-2); overflow: hidden; }
.gs_eyebrow { margin: 0 0 2px; font-size: 10px; line-height: 16px; font-weight: 600; letter-spacing: 1.3px; color: var(--dsw-alias-label-secondary); }
.gs_title { margin: 0; font-size: 25px; line-height: 1.25; font-weight: 650; letter-spacing: .01em; }
.gs_subtitle { margin: 3px 0 0; font-size: 12.5px; line-height: 20px; color: var(--dsw-alias-label-secondary); max-width: 640px; }
.gs_headerRight { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 6px; max-width: 430px; }
.gs_pill { display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border: 1px solid var(--dsw-alias-border-l1); border-radius: 999px; background: var(--dsw-alias-bg-layer-1); color: var(--dsw-alias-label-secondary); font-size: 11px; line-height: 17px; white-space: nowrap; }
.gs_pillAccent { border-color: color-mix(in srgb, var(--dsw-alias-brand-primary) 45%, var(--dsw-alias-border-l1)); color: var(--dsw-alias-label-primary); }
.gs_dot { width: 6px; height: 6px; flex: none; border-radius: 50%; background: var(--dsw-alias-state-success-primary); }
.gs_dotOff { background: var(--dsw-alias-state-warn-primary); }
.gs_notice { margin: 0; padding: 9px 12px; border: 1px solid var(--dsw-alias-border-l1); border-radius: 11px; background: var(--dsw-alias-bg-layer-1); color: var(--dsw-alias-label-secondary); font-size: 12px; line-height: 19px; }
.gs_noticeError { border-color: color-mix(in srgb, var(--dsw-alias-state-error-primary) 55%, var(--dsw-alias-border-l1)); color: var(--dsw-alias-state-error-primary); }
.gs_noticeOk { border-color: color-mix(in srgb, var(--dsw-alias-state-success-primary) 45%, var(--dsw-alias-border-l1)); }
.gs_noticeWarn { border-color: color-mix(in srgb, var(--dsw-alias-state-warn-primary) 45%, var(--dsw-alias-border-l1)); }
.gs_grid { display: grid; grid-template-columns: minmax(0, 1.06fr) minmax(0, .94fr); gap: 16px; align-items: start; }
.gs_col { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.gs_card { border: 1px solid var(--dsw-alias-border-l1); border-radius: 16px; background: var(--dsw-alias-bg-layer-1); padding: 15px; display: flex; flex-direction: column; gap: 11px; min-width: 0; }
.gs_cardHead { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.gs_cardHeadRow { flex-direction: row; align-items: center; justify-content: space-between; gap: 10px; }
.gs_cardTitle { margin: 0; font-size: 14px; line-height: 20px; font-weight: 650; }
.gs_cardSub { margin: 0; font-size: 11.5px; line-height: 18px; color: var(--dsw-alias-label-secondary); }
.gs_field { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.gs_seedLock { display: flex; align-items: center; gap: 4px; font-size: 10.5px; line-height: 15px; color: var(--dsw-alias-label-secondary); }
.gs_seedLock input { width: 12px; height: 12px; margin: 0; accent-color: var(--dsw-alias-brand-primary); }
.gs_fieldTop { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.gs_label { font-size: 11.5px; line-height: 17px; font-weight: 600; color: var(--dsw-alias-label-secondary); }
.gs_hint { margin: 0; font-size: 11px; line-height: 17px; color: var(--dsw-alias-label-secondary); }
.gs_textarea, .gs_editor { display: block; width: 100%; border: 1px solid var(--dsw-alias-border-l2); border-radius: 11px; background: var(--dsw-alias-bg-base); color: var(--dsw-alias-label-primary); padding: 10px 11px; font: inherit; font-size: 12.5px; line-height: 1.6; resize: vertical; }
.gs_textarea { min-height: 96px; }
.gs_textarea::placeholder, .gs_editor::placeholder { color: var(--dsw-alias-label-secondary); opacity: 1; }
.gs_textarea:disabled, .gs_editor:disabled { opacity: .6; }
.gs_editor { font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; font-size: 11.5px; line-height: 1.5; min-height: 250px; white-space: pre; overflow: auto; tab-size: 2; }
.gs_params { display: grid; grid-template-columns: 1fr 1fr 1.15fr; gap: 8px; align-items: end; }
.gs_paramsWide { grid-column: 1 / -1; }
.gs_param { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.gs_input, .gs_select { display: block; width: 100%; height: 32px; border: 1px solid var(--dsw-alias-border-l1); border-radius: 9px; background: var(--dsw-alias-bg-base); color: var(--dsw-alias-label-primary); padding: 4px 8px; font: inherit; font-size: 12px; }
.gs_chips { display: flex; flex-wrap: wrap; gap: 6px; }
.gs_chip { appearance: none; border: 1px solid var(--dsw-alias-border-l1); border-radius: 999px; background: var(--dsw-alias-bg-base); color: var(--dsw-alias-label-secondary); padding: 4px 10px; font: inherit; font-size: 11px; line-height: 17px; cursor: pointer; white-space: nowrap; }
.gs_chip:hover:not(:disabled) { color: var(--dsw-alias-label-primary); border-color: var(--dsw-alias-border-l2); }
.gs_chip[aria-pressed="true"] { border-color: var(--dsw-alias-brand-primary); color: var(--dsw-alias-label-primary); background: color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, var(--dsw-alias-bg-base)); }
.gs_chip:disabled { opacity: .55; cursor: default; }
.gs_actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.gs_btn { appearance: none; display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 32px; border: 1px solid var(--dsw-alias-border-l2); border-radius: 9px; background: var(--dsw-alias-bg-base); color: var(--dsw-alias-label-primary); padding: 5px 11px; font: inherit; font-size: 12px; line-height: 18px; font-weight: 550; cursor: pointer; white-space: nowrap; text-decoration: none; }
.gs_btn:hover:not(:disabled) { border-color: var(--dsw-alias-brand-primary); }
.gs_btn:disabled { opacity: .55; cursor: default; }
.gs_btnPrimary { border-color: var(--dsw-alias-brand-primary); background: var(--dsw-alias-brand-primary); color: var(--dsw-alias-bg-base); font-weight: 650; padding: 6px 14px; min-height: 36px; }
.gs_btnPrimary:hover:not(:disabled) { filter: brightness(1.06); border-color: var(--dsw-alias-brand-primary); }
.gs_btnDanger { color: var(--dsw-alias-state-error-primary); }
.gs_btnTiny { min-height: 26px; padding: 2px 8px; font-size: 11px; border-radius: 7px; }
.gs_btn[aria-pressed="true"] { border-color: var(--dsw-alias-brand-primary); background: color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, var(--dsw-alias-bg-base)); }
.gs_page button:focus-visible, .gs_page a:focus-visible, .gs_page textarea:focus-visible, .gs_page input:focus-visible, .gs_page select:focus-visible { outline: var(--dsw-focus-ring-width, 2px) solid var(--dsw-focus-ring-color, var(--dsw-alias-state-business-primary, var(--dsw-alias-brand-primary))); outline-offset: 2px; }
.gs_spinner { display: inline-block; width: 13px; height: 13px; flex: none; border: 2px solid currentColor; border-right-color: transparent; border-radius: 50%; animation: gs_spin .8s linear infinite; }
@keyframes gs_spin { to { transform: rotate(360deg); } }
.gs_presets { display: grid; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); gap: 8px; }
.gs_preset { appearance: none; display: flex; flex-direction: column; gap: 4px; align-items: stretch; border: 1px solid var(--dsw-alias-border-l1); border-radius: 11px; background: var(--dsw-alias-bg-base); color: var(--dsw-alias-label-primary); padding: 5px; text-align: left; font: inherit; cursor: pointer; min-width: 0; overflow: hidden; }
.gs_preset:hover:not(:disabled) { border-color: var(--dsw-alias-border-l2); }
.gs_preset[aria-pressed="true"] { border-color: var(--dsw-alias-brand-primary); box-shadow: 0 0 0 1px var(--dsw-alias-brand-primary); }
.gs_preset:disabled { opacity: .6; cursor: default; }
.gs_presetImg { display: block; width: 100%; aspect-ratio: 16 / 10; object-fit: cover; border-radius: 7px; background: var(--dsw-alias-bg-layer-2); }
.gs_presetImgEmpty { display: grid; place-items: center; color: var(--dsw-alias-label-secondary); font-size: 14px; }
.gs_previewImageFallback { display: grid; place-items: center; min-height: 180px; padding: 20px; color: var(--dsw-alias-label-secondary); font-size: 12px; text-align: center; }
.gs_presetName { font-size: 11px; line-height: 16px; font-weight: 600; padding: 0 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gs_presetMeta { font-size: 10px; line-height: 14px; color: var(--dsw-alias-label-secondary); padding: 0 2px; }
.gs_editorBar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.gs_editorBtns { display: flex; gap: 6px; flex-wrap: wrap; }
.gs_editorInfo { font-size: 11px; line-height: 17px; min-width: 0; overflow-wrap: anywhere; }
.gs_editorOk { color: var(--dsw-alias-label-secondary); }
.gs_editorBad { color: var(--dsw-alias-state-error-primary); }
.gs_previewCard { min-height: 200px; }
.gs_working { display: flex; align-items: flex-start; gap: 10px; border: 1px solid color-mix(in srgb, var(--dsw-alias-brand-primary) 35%, var(--dsw-alias-border-l1)); border-radius: 12px; padding: 11px 12px; background: color-mix(in srgb, var(--dsw-alias-brand-primary) 7%, var(--dsw-alias-bg-layer-1)); }
.gs_working .gs_spinner { margin-top: 3px; color: var(--dsw-alias-brand-primary); }
.gs_working strong { font-size: 12.5px; line-height: 19px; font-weight: 650; }
.gs_workingTime { margin: 3px 0 0; font-size: 11px; line-height: 16px; color: var(--dsw-alias-label-secondary); font-variant-numeric: tabular-nums; }
.gs_empty { border: 1px dashed var(--dsw-alias-border-l2); border-radius: 13px; padding: 26px 16px; text-align: center; color: var(--dsw-alias-label-secondary); }
.gs_empty h3 { margin: 0 0 5px; font-size: 13px; color: var(--dsw-alias-label-primary); }
.gs_empty p { margin: 0; font-size: 11.5px; line-height: 18px; }
.gs_previewImageWrap { border: 1px solid var(--dsw-alias-border-l1); border-radius: 12px; overflow: hidden; background: var(--dsw-alias-bg-base); }
.gs_previewImage { display: block; width: 100%; max-height: 62vh; object-fit: contain; }
.gs_errorBox { border: 1px solid color-mix(in srgb, var(--dsw-alias-state-error-primary) 50%, var(--dsw-alias-border-l1)); border-radius: 11px; padding: 9px 11px; background: color-mix(in srgb, var(--dsw-alias-state-error-primary) 7%, var(--dsw-alias-bg-layer-1)); }
.gs_errorBox strong { display: block; font-size: 11.5px; line-height: 17px; color: var(--dsw-alias-state-error-primary); }
.gs_errorBox p { margin: 3px 0 0; font-size: 11.5px; line-height: 18px; color: var(--dsw-alias-label-primary); overflow-wrap: anywhere; white-space: pre-wrap; }
.gs_staleNote { margin: 0; padding: 5px 9px; border-left: 2px solid var(--dsw-alias-state-warn-primary); font-size: 11.5px; line-height: 17px; color: var(--dsw-alias-label-primary); }
.gs_promptText { margin: 0; font-size: 13px; line-height: 20px; font-weight: 550; overflow-wrap: anywhere; white-space: pre-wrap; }
.gs_meta { margin: 0; font-size: 11px; line-height: 17px; color: var(--dsw-alias-label-secondary); overflow-wrap: anywhere; }
.gs_metaRow { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: center; }
.gs_mono { font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; font-size: 10.5px; }
.gs_divider { height: 1px; background: var(--dsw-alias-border-l1); border: 0; margin: 2px 0; width: 100%; }
.gs_rating { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; border: 1px solid var(--dsw-alias-border-l1); border-radius: 11px; padding: 8px 10px; background: var(--dsw-alias-bg-base); }
.gs_ratingTitle { font-size: 11.5px; font-weight: 600; color: var(--dsw-alias-label-secondary); }
.gs_range { flex: 1 1 130px; min-width: 110px; accent-color: var(--dsw-alias-brand-primary); }
.gs_ratingNum { width: 58px; height: 28px; border: 1px solid var(--dsw-alias-border-l1); border-radius: 7px; background: var(--dsw-alias-bg-layer-1); color: var(--dsw-alias-label-primary); padding: 2px 6px; font: inherit; font-size: 12px; text-align: right; }
.gs_versions { display: flex; flex-direction: column; gap: 6px; }
.gs_version { display: flex; align-items: center; justify-content: space-between; gap: 8px; border: 1px solid var(--dsw-alias-border-l1); border-radius: 10px; padding: 6px 9px; background: var(--dsw-alias-bg-base); }
.gs_version[data-current="true"] { border-color: color-mix(in srgb, var(--dsw-alias-brand-primary) 45%, var(--dsw-alias-border-l1)); }
.gs_versionMain { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.gs_versionName { font-size: 11.5px; line-height: 17px; font-weight: 600; }
.gs_versionName small { font-weight: 500; color: var(--dsw-alias-label-secondary); margin-left: 5px; }
.gs_versionMeta { font-size: 10.5px; line-height: 15px; color: var(--dsw-alias-label-secondary); overflow-wrap: anywhere; }
.gs_hist { display: flex; flex-direction: column; gap: 6px; max-height: 520px; overflow-y: auto; padding-right: 2px; }
.gs_histItem { appearance: none; display: flex; align-items: center; gap: 9px; width: 100%; border: 1px solid var(--dsw-alias-border-l1); border-radius: 11px; background: var(--dsw-alias-bg-base); color: var(--dsw-alias-label-primary); padding: 6px 8px; text-align: left; font: inherit; cursor: pointer; min-width: 0; }
.gs_histItem:hover { border-color: var(--dsw-alias-border-l2); }
.gs_histItem[aria-pressed="true"] { border-color: var(--dsw-alias-brand-primary); background: color-mix(in srgb, var(--dsw-alias-brand-primary) 7%, var(--dsw-alias-bg-base)); }
.gs_histItem:disabled { opacity: .55; cursor: default; }
.gs_histItem:disabled:hover { border-color: var(--dsw-alias-border-l1); }
.gs_histImg { width: 54px; height: 38px; flex: none; object-fit: cover; border-radius: 7px; background: var(--dsw-alias-bg-layer-2); }
.gs_histImgEmpty { display: grid; place-items: center; color: var(--dsw-alias-label-secondary); font-size: 14px; border: 1px dashed var(--dsw-alias-border-l2); }
.gs_histBody { min-width: 0; flex: 1 1 auto; display: flex; flex-direction: column; gap: 1px; }
.gs_histPrompt { font-size: 12px; line-height: 17px; font-weight: 550; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.gs_histMeta { font-size: 10px; line-height: 15px; color: var(--dsw-alias-label-secondary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gs_histErrorLine { font-size: 10px; line-height: 15px; color: var(--dsw-alias-state-error-primary); display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; }
.gs_histSide { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 2px; font-size: 10px; line-height: 15px; }
.gs_histScore { color: var(--dsw-alias-label-secondary); white-space: nowrap; }
.gs_histFailed { color: var(--dsw-alias-state-error-primary); white-space: nowrap; }
.gs_star { color: var(--dsw-alias-state-warn-primary); font-size: 12px; line-height: 15px; }
.gs_footer { border: 1px solid var(--dsw-alias-border-l1); border-radius: 14px; background: var(--dsw-alias-bg-layer-1); padding: 12px 14px; display: flex; flex-direction: column; gap: 5px; }
.gs_footerTitle { margin: 0; font-size: 11.5px; line-height: 17px; font-weight: 650; color: var(--dsw-alias-label-secondary); }
.gs_footer p { margin: 0; font-size: 11px; line-height: 18px; color: var(--dsw-alias-label-secondary); overflow-wrap: anywhere; }
.gs_footer .gs_mono { color: var(--dsw-alias-label-secondary); }
.gs_loading { height: 100%; display: grid; place-items: center; padding: 32px; }
.gs_loadingBox { display: flex; align-items: center; gap: 9px; color: var(--dsw-alias-label-secondary); font-size: 12px; }
.gs_srOnly { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
@media (max-width: 1080px) {
  .gs_grid { display: flex; flex-direction: column; align-items: stretch; }
  .gs_col { display: contents; }
  .gs_grid [data-area="compose"] { order: 1; }
  .gs_grid [data-area="preview"] { order: 2; }
  .gs_grid [data-area="presets"] { order: 3; }
  .gs_grid [data-area="editor"] { order: 4; }
  .gs_grid [data-area="history"] { order: 5; }
  .gs_grid [data-area="footer"] { order: 6; }
  .gs_headerRight { max-width: none; justify-content: flex-start; }
}
@media (max-width: 560px) {
  .gs_page { padding-left: calc(13px + var(--dsh-frame-leading-clearance, 0px)); padding-right: 13px; }
  .gs_params { grid-template-columns: 1fr 1fr; }
  .gs_params > .gs_paramWide { grid-column: 1 / -1; }
  .gs_presets { grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); }
  .gs_card { padding: 12px; }
  .gs_hist { max-height: 420px; }
}
@media (prefers-reduced-motion: reduce) { .gs_spinner { animation: none; } }

/* ── Round 3 · 画室 simplified first screen (dark, single canvas) ── */
.gs_page.gs_simplePage {
  background: #0d0e11;
  color: #ede8dc;
  padding: calc(16px + var(--dsh-frame-top-clearance, 0px)) 20px 20px calc(20px + var(--dsh-frame-leading-clearance, 0px));
  overflow-y: auto;
  height: 100%;
}
.gs_simple {
  width: 100%; max-width: 1120px; margin: 0 auto;
  min-height: calc(100vh - 72px - var(--dsh-frame-top-clearance, 0px));
  display: flex; flex-direction: column; gap: 12px; min-width: 0;
}
.gs_simpleTop { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; min-width: 0; }
.gs_room { margin: 0; font-size: 19px; line-height: 1.2; font-weight: 650; letter-spacing: .07em; color: #f2eee4; }
.gs_histDetails { margin-left: auto; color: #b6ad9c; font-size: 13px; max-width: 100%; }
.gs_histDetails > summary, .gs_advDetails > summary { list-style: none; cursor: pointer; padding: 5px 2px; user-select: none; }
.gs_histDetails > summary::-webkit-details-marker, .gs_advDetails > summary::-webkit-details-marker { display: none; }
.gs_histDetails > summary::after { content: '↓'; margin-left: 5px; font-size: 11px; opacity: .65; }
.gs_histDetails[open] { flex-basis: 100%; }
.gs_histDetails[open] > summary { text-align: right; }
.gs_histBody { margin-top: 8px; }
.gs_histBody > .gs_card { background: #14151a; }
.gs_hero {
  position: relative; width: 100%; flex: 1 1 auto;
  height: calc(100vh - 255px - var(--dsh-frame-top-clearance, 0px));
  min-height: 260px; max-height: 720px;
  display: flex; align-items: center; justify-content: center;
  background: #121318; border: 1px solid #27272d; border-radius: 18px;
  overflow: hidden;
}
.gs_heroImg { width: 100%; height: 100%; max-width: 100%; max-height: 100%; display: block; object-fit: contain; background: #101116; }
.gs_heroEmpty { background: #121318; }
.gs_heroExample { opacity: .94; }
.gs_heroFallback { padding: 24px; color: #a49b8d; font-size: 13px; text-align: center; }
.gs_exampleTag {
  position: absolute; top: 13px; right: 13px; z-index: 2;
  padding: 4px 9px; border-radius: 6px; border: 1px solid #474237;
  background: #24221e; color: #e2d7bf; font-size: 11px; letter-spacing: .01em;
}
.gs_simpleError { margin: 0; color: #f0a093; font-size: 13px; line-height: 20px; padding: 0 2px; }
.gs_promptBar { display: flex; align-items: stretch; gap: 10px; min-width: 0; }
.gs_simpleInput {
  flex: 1 1 auto; min-width: 0; min-height: 54px; max-height: 130px; resize: vertical;
  padding: 14px 16px; background: #17181d; color: #f1ede4;
  border: 1px solid #34343b; border-radius: 14px; font: inherit; font-size: 16px; line-height: 1.45;
  outline: none;
}
.gs_simpleInput::placeholder { color: #9a9488; opacity: 1; }
.gs_simpleInput:focus { border-color: #bcb096; }
.gs_simpleInput:disabled { opacity: .65; }
.gs_generateBtn {
  flex: none; min-width: 108px; padding: 0 22px; border: 0; border-radius: 14px;
  background: #e9e0cc; color: #17150f; font: inherit; font-size: 16px; font-weight: 650;
  display: inline-flex; align-items: center; justify-content: center; gap: 8px; cursor: pointer;
}
.gs_generateBtn:hover:not(:disabled) { background: #f6ecd9; }
.gs_generateBtn:disabled { opacity: .55; cursor: default; }
.gs_cancelBtn {
  flex: none; border: 1px solid #3a3833; background: transparent; color: #d1c8b6;
  border-radius: 14px; padding: 0 13px; font: inherit; font-size: 13px; cursor: pointer;
}
.gs_cancelBtn:hover { background: #1b1c21; color: #f1eadb; }
.gs_quick { display: flex; align-items: center; gap: 9px 14px; flex-wrap: wrap; min-width: 0; color: #aeaa9d; font-size: 12px; }
.gs_qGroup { display: inline-flex; align-items: center; gap: 6px; min-width: 0; }
.gs_qCaption { color: #8e897d; white-space: nowrap; }
.gs_qSelect {
  border: 1px solid #303138; background: #16171b; color: #e8e2d6; border-radius: 8px;
  padding: 5px 7px; font: inherit; font-size: 12px; outline: none; max-width: 140px;
}
.gs_aspects { display: inline-flex; gap: 4px; }
.gs_aspectBtn {
  border: 1px solid #303138; background: transparent; color: #b8b1a1; border-radius: 999px;
  padding: 4px 12px; font: inherit; font-size: 12px; cursor: pointer; line-height: 1.5;
}
.gs_aspectBtn[aria-pressed="true"] { background: #e8e0cd; border-color: #e8e0cd; color: #17150f; }
.gs_qLink { color: #e2d7bf; text-decoration: none; border-bottom: 1px solid #665e4d; padding-bottom: 1px; cursor: pointer; }
.gs_qLinkOff { color: #66635b; border-bottom-color: #3b3a35; cursor: default; }
.gs_qSpacer { flex: 1 1 auto; }
.gs_advDetails { color: #978f80; font-size: 12px; }
.gs_advDetails[open] { flex-basis: 100%; order: 99; }
.gs_advDetails summary { padding: 4px 0; }
.gs_moreBody { display: flex; flex-direction: column; gap: 16px; margin-top: 12px; }
.gs_moreBody > .gs_card { background: #14151a; border-color: #2a2a30; }
.gs_moreBody .gs_card { color: #e8e2d4; }
.gs_moreBody .gs_cardTitle, .gs_moreBody .gs_label { color: #e8e2d4; }
@media (max-width: 760px) {
  .gs_page.gs_simplePage { padding-left: calc(12px + var(--dsh-frame-leading-clearance, 0px)); padding-right: 12px; }
  .gs_simple { min-height: 0; }
  .gs_hero { height: auto; min-height: 0; aspect-ratio: 16 / 10; }
  .gs_promptBar { flex-direction: column; }
  .gs_generateBtn { min-height: 48px; }
  .gs_qSpacer { display: none; }
  .gs_quick { gap: 8px 12px; }
}


/* ── Round 4 · Studio, editorial dark canvas, one-piece composer ── */
.gs_page.gs_simplePage {
  padding: calc(20px + var(--dsh-frame-top-clearance, 0px)) 24px 22px calc(24px + var(--dsh-frame-leading-clearance, 0px));
  background: radial-gradient(1200px 580px at 50% -10%, #1a1a18 0%, #0e0f12 55%, #0c0d10 100%);
}
.gs_simple { max-width: 1100px; min-height: calc(100vh - 78px - var(--dsh-frame-top-clearance, 0px)); gap: 11px; }
.gs_topbar { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.gs_titleWrap { min-width: 0; }
.gs_room { font-size: 22px; letter-spacing: .12em; font-weight: 600; color: #f4efe2; }
.gs_tagline { margin: 3px 0 0; color: #989183; font-size: 12.5px; line-height: 18px; letter-spacing: .015em; }
.gs_topbar .gs_histDetails { margin-left: auto; font-size: 12.5px; }
.gs_hero {
  height: calc(100vh - 292px - var(--dsh-frame-top-clearance, 0px));
  min-height: 245px; max-height: 680px; border-radius: 24px;
  border: 1px solid #2b2b30;
  background: radial-gradient(700px 400px at 50% 42%, #15171b 0%, #0d0f12 80%);
  box-shadow: 0 26px 80px rgba(0,0,0,.32), inset 0 0 0 1px rgba(255,255,255,.015);
}
.gs_exampleTag { top: 15px; right: 16px; padding: 5px 11px; border-color: #50483a; background: #1e1b17; color: #decda8; letter-spacing: .02em; }
.gs_simpleError { padding: 0 4px; }
.gs_composer {
  background: linear-gradient(180deg, #17181d 0%, #121318 100%);
  border: 1px solid #2c2d34; border-radius: 20px;
  padding: 11px 12px 9px;
  box-shadow: 0 18px 60px rgba(0,0,0,.34), inset 0 1px 0 rgba(255,255,255,.025);
  position: relative; z-index: 4;
}
.gs_composerInput {
  display: block; width: 100%; min-height: 26px; height: 56px; max-height: 144px; resize: vertical;
  padding: 4px 7px 7px; background: transparent; border: 0; outline: 0;
  color: #f4efe2; font: inherit; font-size: 17px; line-height: 1.55;
}
.gs_composerInput::placeholder { color: #8d887d; opacity: 1; }
.gs_composerInput:focus { outline: none; }
.gs_composerInput:disabled { opacity: .62; }
.gs_composerBar { display: flex; align-items: center; gap: 9px 12px; flex-wrap: wrap; border-top: 1px solid #24252b; padding-top: 8px; min-width: 0; }
.gs_composerBar .gs_qCaption { font-size: 11.5px; color: #817c72; }
.gs_composerBar .gs_aspectGroup { display: inline-flex; align-items: center; gap: 6px; }
.gs_composerBar .gs_generateBtn { height: 40px; min-width: 104px; padding: 0 20px; font-size: 15px; border-radius: 12px; }
.gs_composerBar .gs_cancelBtn { height: 40px; border-radius: 12px; }
.gs_composerBar .gs_qLink { margin: 0 2px; }
.gs_styleMenu { position: relative; }
.gs_styleSummary {
  list-style: none; display: inline-flex; align-items: center; gap: 7px; height: 36px;
  padding: 3px 10px 3px 4px; border: 1px solid #35363d; border-radius: 999px;
  background: #1c1d22; color: #e8e1d2; font: inherit; font-size: 12.5px; cursor: pointer; user-select: none;
  white-space: nowrap;
}
.gs_styleSummary::-webkit-details-marker { display: none; }
.gs_styleSummary:hover { border-color: #77694f; }
.gs_styleThumb { width: 28px; height: 28px; display: block; border-radius: 50%; object-fit: cover; background: #0d0f12; }
.gs_styleThumbFallback { display: inline-block; width: 28px; height: 28px; border-radius: 50%; background: #23242b; }
.gs_styleName { max-width: 110px; overflow: hidden; text-overflow: ellipsis; }
.gs_styleChev { font-size: 10px; color: #a49b89; }
.gs_stylePanel {
  position: absolute; left: 0; bottom: calc(100% + 10px); z-index: 50;
  display: grid; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); gap: 8px;
  width: min(560px, calc(100vw - 52px)); max-height: min(52vh, 360px); overflow: auto;
  padding: 10px; background: #17181d; border: 1px solid #38383f; border-radius: 18px;
  box-shadow: 0 28px 80px rgba(0,0,0,.62);
}
.gs_styleOption {
  display: flex; flex-direction: column; gap: 4px; min-width: 0; padding: 4px;
  border: 1px solid transparent; border-radius: 12px; background: #1e1f25; color: #ddd6c4;
  cursor: pointer; font: inherit; text-align: center;
}
.gs_styleOption:hover:not(:disabled) { background: #25262d; border-color: #4a453b; }
.gs_styleOption[aria-pressed="true"] { border-color: #d7c5a3; background: #26251f; box-shadow: 0 0 0 1px #d7c5a3 inset; }
.gs_styleOption:disabled { opacity: .55; cursor: default; }
.gs_styleOptionImg { width: 100%; aspect-ratio: 1; display: block; object-fit: cover; border-radius: 8px; background: #0d0f12; }
.gs_styleOptionName { font-size: 11px; line-height: 16px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gs_advDetails { align-self: flex-end; margin-top: -4px; }
.gs_advDetails[open] { align-self: stretch; }
.gs_advDetails summary { opacity: .72; }
.gs_advDetails summary:hover { opacity: 1; color: #d4c9b5; }
@media (max-width: 760px) {
  .gs_page.gs_simplePage { padding-left: calc(12px + var(--dsh-frame-leading-clearance, 0px)); padding-right: 12px; }
  .gs_hero { height: auto; min-height: 0; aspect-ratio: 16 / 10; border-radius: 18px; }
  .gs_composer { border-radius: 16px; padding: 9px 9px 8px; }
  .gs_composerInput { font-size: 15px; height: 48px; }
  .gs_composerBar .gs_generateBtn { flex: 1 1 auto; }
  .gs_composerBar .gs_qSpacer { display: block; flex-basis: 100%; height: 0; }
  .gs_stylePanel { position: fixed; left: 12px; right: 12px; bottom: auto; top: 12vh; width: auto; max-height: 68vh; grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); }
  .gs_advDetails { align-self: stretch; }
}

`


    const VOICE_CSS = `
.gs_voiceRow { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-top:6px; }
.gs_voiceMic { display:inline-flex; align-items:center; gap:6px; border:1px solid var(--dsw-alias-border-l2); border-radius:999px; background:var(--dsw-alias-bg-base); color:var(--dsw-alias-label-primary); padding:5px 11px; font:inherit; font-size:12px; line-height:1.2; cursor:pointer; }
.gs_voiceMic:hover:not(:disabled) { border-color:var(--dsw-alias-brand-primary, var(--dsw-alias-border-l1)); }
.gs_voiceMic:disabled { opacity:.55; cursor:default; }
.gs_voiceMic[aria-pressed="true"] { border-color:var(--dsw-alias-brand-primary, var(--dsw-alias-border-l1)); }
.gs_voiceHint { color:var(--dsw-alias-label-secondary); font-size:11px; }
.gs_voicePanel { margin-top:6px; padding:8px 10px; border:1px solid var(--dsw-alias-border-l2); border-radius:10px; background:var(--dsw-alias-bg-base); font-size:12px; line-height:1.5; }
.gs_voiceTime { font-variant-numeric:tabular-nums; font-weight:600; }
.gs_voiceError { color:var(--dsw-alias-state-error, #b4453f); }
.gs_voiceActions { display:flex; gap:6px; flex-wrap:wrap; margin-top:6px; }
.gs_voicePreview { white-space:pre-wrap; overflow-wrap:anywhere; max-height:140px; overflow:auto; padding:6px 8px; margin:4px 0 0; border-radius:7px; background:var(--dsw-alias-bg-l2, rgba(128,128,128,.10)); }
.gs_voiceDot { width:7px; height:7px; border-radius:50%; background:var(--dsw-alias-state-error, #b4453f); display:inline-block; margin-right:5px; }
@media (max-width:600px){ .gs_voiceHint { display:none; } }
`



    Object.assign(en, {
      'voice.start': 'Voice input', 'voice.hint': 'Mic is requested only after you press. Local only. It never submits or generates.',
      'voice.checking': 'Checking local Chinese recognizer…', 'voice.recording': 'Recording', 'voice.stop': 'Stop & transcribe',
      'voice.cancel': 'Cancel', 'voice.transcribing': 'Transcribing locally…', 'voice.preview': 'Transcript preview (not inserted)',
      'voice.insert': 'Insert at caret / selection', 'voice.discard': 'Discard transcript', 'voice.dismiss': 'Dismiss',
      'voice.inserted': 'Inserted {count} characters. Original text kept; nothing was submitted, rewritten or generated.',
      'voice.discarded': 'Discarded. Original text unchanged.', 'voice.cancelled': 'Cancelled. Original text unchanged.',
      'voice.switched': 'Switched context; voice was cancelled. Original text unchanged.',
      'voice.tooLong': 'Insertion would exceed {max} characters. Nothing inserted; edit the text and retry.',
      'voice.noService': 'The official voice service is unavailable. Original text unchanged; you can keep typing.',
      'voice.noProvider': 'No local sensevoice-local Chinese recognizer (host-local) was found. No recording started; you can keep typing.',
      'voice.notLocal': 'sensevoice-local is not host-local. Refused; no cloud fallback. You can keep typing.',
      'voice.noZh': 'sensevoice-local does not advertise Chinese (zh). No recording started.',
      'voice.notReady': 'Local sensevoice-local is not ready ({phase}). No recording, no download; you can keep typing.',
      'voice.permission': 'Microphone permission was not granted. No recording; you can keep typing.',
      'voice.noDevice': 'No usable microphone was found. You can keep typing.',
      'voice.capture': 'Microphone capture failed. Original text unchanged; you can keep typing.',
      'voice.tooLarge': 'The recording exceeds the service limit. Nothing transcribed; original text unchanged.',
      'voice.empty': 'No text was recognized. Original text unchanged.', 'voice.failed': 'Transcription failed. Original text unchanged; you can keep typing.',
      'voice.disconnected': 'The voice connection was interrupted. Original text unchanged; you can keep typing.',
      'voice.limited': 'Reached the {seconds}s limit and stopped automatically.',
      'voice.localNote': 'Local only · sensevoice-local · zh', 'voice.count': '{count} characters',
    })
    Object.assign(zh, {
      'voice.start': '语音输入', 'voice.hint': '点按后才申请麦克风；仅本机转写，不会提交或出图。',
      'voice.checking': '正在检查本机中文识别器…', 'voice.recording': '正在录音', 'voice.stop': '停止并转写',
      'voice.cancel': '取消', 'voice.transcribing': '本机转写中…', 'voice.preview': '转写预览（尚未插入）',
      'voice.insert': '插入到光标/选区', 'voice.discard': '放弃转写', 'voice.dismiss': '关闭提示',
      'voice.inserted': '已插入 {count} 字。原文保留，未提交、未扩写、未出图。',
      'voice.discarded': '已放弃，原文未改。', 'voice.cancelled': '已取消，原文未改。',
      'voice.switched': '已切换，语音取消，原文未改。',
      'voice.tooLong': '插入后会超过 {max} 字上限，未插入；可缩短文字后再试。',
      'voice.noService': '官方语音服务当前不可用。原文未改，仍可继续打字。',
      'voice.noProvider': '未找到本机 sensevoice-local 中文识别器（host-local）。未录音，仍可打字。',
      'voice.notLocal': 'sensevoice-local 不在本机（host-local），已拒绝使用，不会转用云端。仍可打字。',
      'voice.noZh': 'sensevoice-local 未声明支持中文（zh）。未录音。',
      'voice.notReady': '本机 sensevoice-local 尚未就绪（{phase}）。未录音、不会下载，仍可打字。',
      'voice.permission': '未获得麦克风权限。未录音，仍可继续打字。',
      'voice.noDevice': '找不到可用麦克风，仍可继续打字。',
      'voice.capture': '麦克风采集失败。原文未改，仍可继续打字。',
      'voice.tooLarge': '录音超过服务上限，未转写；原文未改。',
      'voice.empty': '没有识别到文字，原文未改。', 'voice.failed': '转写失败。原文未改，仍可继续打字。',
      'voice.disconnected': '语音连接中断。原文未改，仍可继续打字。',
      'voice.limited': '已达最长 {seconds} 秒，已自动停止。',
      'voice.localNote': '仅本机 · sensevoice-local · 中文', 'voice.count': '{count} 字',
    })


    function translate(t, key, vars) {
      let text
      try {
        text = t(key)
      } catch {
        text = undefined
      }
      if (typeof text !== 'string' || text === '' || text === key) text = en[key] ?? key
      if (vars === undefined) return text
      for (const [name, value] of Object.entries(vars)) text = text.split(`{${name}}`).join(String(value))
      return text
    }

    function prettyGvl(value) {
      try { return JSON.stringify(value, null, 2) } catch { return '' }
    }

    function fmtDate(value) {
      const date = new Date(value)
      if (Number.isNaN(date.getTime())) return String(value ?? '')
      try {
        return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(date)
      } catch {
        return date.toLocaleString()
      }
    }

    function fmtSeconds(value) {
      const number = Number(value)
      if (!Number.isFinite(number)) return '—'
      return number >= 10 ? number.toFixed(1) : number.toFixed(2)
    }

    /** Empty strings, whitespace and non-integers are invalid — never coerce '' to 0. */
    /** Seed chosen for the next default landscape click (deterministic LCG step). */
    function nextSeed(previous) {
      const base = Number.isInteger(Number(previous)) ? Number(previous) : 20261221
      const next = (Math.imul(base ^ 0x5bd1e995, 1664525) + 1013904223) >>> 0
      return next % 2147483647
    }

    function toWholeNumber(value) {
      if (value === '' || value === null || value === undefined) return NaN
      if (typeof value === 'string' && value.trim() === '') return NaN
      const number = Number(value)
      return Number.isInteger(number) ? number : NaN
    }

    let activeSignal = null
    let activeController = null

    async function callHost(payload, signal) {
      if (signal === undefined && activeSignal !== null) signal = activeSignal
      let response
      try {
        response = await fetch(ROUTE, {
          method: 'POST',
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(payload),
          signal,
        })
      } catch (error) {
        if (error?.name === 'AbortError') throw error
        throw new Error(error?.message ?? String(error))
      }
      let body
      try {
        body = await response.json()
      } catch {
        throw new Error(`HTTP ${response.status}`)
      }
      if (!response.ok || body?.ok !== true) {
        const error = new Error(body?.error?.message ?? `HTTP ${response.status}`)
        error.code = body?.error?.code
        if (body?.record !== undefined) error.record = body.record
        throw error
      }
      return body.value
    }

    function recordImageUrl(record) {
      return `${ROUTE}?asset=image&id=${encodeURIComponent(record.id)}&v=${record.imageRev ?? 0}`
    }

    function styleThumbUrl(id) {
      return `${ROUTE}?asset=style&id=${encodeURIComponent(id)}`
    }

    function GenesisMark({ size = 32 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 64 64', 'aria-hidden': true },
        h('defs', null,
          h('linearGradient', { id: 'gsMarkBg', x1: '8', y1: '4', x2: '56', y2: '60', gradientUnits: 'userSpaceOnUse' },
            h('stop', { offset: '0', stopColor: '#0c1f2d' }),
            h('stop', { offset: '.55', stopColor: '#154a52' }),
            h('stop', { offset: '1', stopColor: '#a55a30' })),
          h('linearGradient', { id: 'gsMarkSun', x1: '30', y1: '12', x2: '46', y2: '32', gradientUnits: 'userSpaceOnUse' },
            h('stop', { offset: '0', stopColor: '#ffe8a8' }),
            h('stop', { offset: '1', stopColor: '#ff8a4b' }))),
        h('rect', { x: '2', y: '2', width: '60', height: '60', rx: '15', fill: 'url(#gsMarkBg)' }),
        h('circle', { cx: '40', cy: '23', r: '9.5', fill: 'url(#gsMarkSun)' }),
        h('path', { d: 'M9 43c7-5.5 13-6.4 20-3.2 6 2.8 11 2.2 17-1.4 3-1.8 5.4-4.2 7-6.8V52H9Z', fill: '#9fe6c8', fillOpacity: '.5' }),
        h('path', { d: 'M10 46.2c6.2-4.4 11.6-5.2 18-2.4 5.8 2.5 10.7 2 16.4-1.2 3.2-1.8 5.6-3.9 7.5-6V52H10Z', fill: '#0a1c26', fillOpacity: '.55' }),
        h('path', { d: 'M13 38.5c4.6-3.8 9-5.8 14.2-5.8 5.7 0 11 2.2 17.8 6.5', fill: 'none', stroke: '#e6fff4', strokeOpacity: '.65', strokeWidth: '1.3', strokeLinecap: 'round' }),
        h('path', { d: 'M23.5 14.5l1.7 4.1 4.1 1.7-4.1 1.7-1.7 4.1-1.7-4.1-4.1-1.7 4.1-1.7Z', fill: '#f7f3df', fillOpacity: '.92' }),
      )
    }

    function Spinner() {
      return h('span', { className: 'gs_spinner', 'aria-hidden': true })
    }

    /** An <img> that turns a missing / broken file into readable in-UI feedback. */
    function SafeImage({ src, alt = '', className, fallbackClassName, fallback = '—', lazy = false }) {
      const [failed, setFailed] = useState(false)
      useEffect(() => { setFailed(false) }, [src])
      if (failed) {
        return h('span', { className: fallbackClassName ?? className, role: 'img', 'aria-label': alt || fallback }, fallback)
      }
      return h('img', {
        className, src, alt,
        ...(lazy ? { loading: 'lazy' } : {}),
        onError: () => setFailed(true),
      })
    }

    function SidebarIcon({ size = 20 }) {
      return h('span', { style: { display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }, 'aria-hidden': true },
        h(GenesisMark, { size }))
    }


    function voiceInitialState() {
      return { phase: 'idle', field: null, seconds: 0, limitSeconds: 0, transcript: '', code: '', detail: '', limited: false }
    }

    function getSpeechApi() {
      const ctx = voiceOwnerCtx
      if (!ctx) return null
      try { const main = typeof ctx.get === 'function' ? ctx.get('remote:speech') : null; if (main) return main } catch {}
      try { const remote = (typeof ctx.get === 'function' ? ctx.get('remote') : null) ?? ctx.remote; return remote?.speech ?? null } catch { return null }
    }

    function unwrapRemoteResult(result) {
      if (result && typeof result === 'object' && Object.prototype.hasOwnProperty.call(result, 'ok')) {
        if (result.ok) return result.value
        const error = result.error ?? {}
        const failure = new Error(String(error.message ?? 'voice remote failed'))
        failure.code = String(error.code ?? '')
        failure.details = error.details
        throw failure
      }
      return result
    }

    function pickLocalVoiceProvider(catalog) {
      const providers = catalog && Array.isArray(catalog.providers) ? catalog.providers : []
      const provider = providers.find((item) => item && item.id === VOICE_PROVIDER)
      if (!provider) return { ok: false, error: 'no-provider' }
      if (provider.location !== 'host-local') return { ok: false, error: 'not-local' }
      const languages = Array.isArray(provider.languages) ? provider.languages.map((x) => String(x).toLowerCase()) : []
      if (!languages.some((x) => x === VOICE_LANGUAGE || x.startsWith(VOICE_LANGUAGE + '-'))) return { ok: false, error: 'no-zh' }
      const phase = String(provider.preparation?.phase ?? 'unprepared')
      if (!['ready', 'standby', 'waking'].includes(phase)) return { ok: false, error: 'not-ready', phase }
      return { ok: true, provider, phase }
    }

    function insertTranscript(text, start, end, addition, maxLength) {
      const value = String(text ?? '')
      const added = String(addition ?? '')
      let a = Number.isInteger(start) ? start : value.length
      let b = Number.isInteger(end) ? end : a
      a = Math.max(0, Math.min(value.length, a)); b = Math.max(0, Math.min(value.length, b))
      if (a > b) { const t = a; a = b; b = t }
      if (added === '') return { ok: false, reason: 'empty' }
      if (Number.isFinite(maxLength) && value.length - (b - a) + added.length > maxLength) return { ok: false, reason: 'too-long' }
      return { ok: true, value: value.slice(0, a) + added + value.slice(b), caret: a + added.length, added: added.length }
    }

    function encodeWav16k(samples, sampleRate = 16000) {
      const data = samples ?? []
      const pcm = data.length
      const out = new ArrayBuffer(44 + pcm * 2); const view = new DataView(out)
      const ascii = (at, text) => { for (let i = 0; i < text.length; i++) view.setUint8(at + i, text.charCodeAt(i)) }
      ascii(0, 'RIFF'); view.setUint32(4, 36 + pcm * 2, true); ascii(8, 'WAVE'); ascii(12, 'fmt ')
      view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true)
      view.setUint32(24, sampleRate, true); view.setUint32(28, sampleRate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true)
      ascii(36, 'data'); view.setUint32(40, pcm * 2, true)
      for (let i = 0; i < pcm; i++) { const s = Math.max(-1, Math.min(1, Number(data[i]) || 0)); view.setInt16(44 + i * 2, s < 0 ? s * 32768 : s * 32767, true) }
      return new Uint8Array(out)
    }

    function bytesToBase64(bytes) {
      const table = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
      let out = ''
      for (let i = 0; i < bytes.length; i += 3) {
        const a = bytes[i], b = i + 1 < bytes.length ? bytes[i + 1] : 0, c = i + 2 < bytes.length ? bytes[i + 2] : 0
        out += table[a >> 2] + table[((a & 3) << 4) | (b >> 4)] + (i + 1 < bytes.length ? table[((b & 15) << 2) | (c >> 6)] : '=') + (i + 2 < bytes.length ? table[c & 63] : '=')
      }
      return out
    }

    function voiceErrorCode(error, transcribing = false) {
      const name = String(error?.name ?? ''); const code = String(error?.code ?? ''); const msg = String(error?.message ?? error ?? '')
      if (name === 'NotAllowedError' || name === 'SecurityError' || /permission|denied|notallow/i.test(name + ' ' + code + ' ' + msg)) return 'permission'
      if (name === 'NotFoundError' || name === 'OverconstrainedError' || /no.*(device|microphone)/i.test(msg)) return 'no-device'
      if (/failed to fetch|networkerror|connection|disconnected|gateway\/|offline|econn/i.test(name + ' ' + code + ' ' + msg)) return 'disconnected'
      return transcribing ? 'failed' : 'capture'
    }

    async function blobToPcm16Wav(blob) {
      const AC = window.AudioContext || window.webkitAudioContext
      if (typeof AC !== 'function') throw new Error('AudioContext is unavailable')
      const ac = new AC()
      try {
        const decoded = await ac.decodeAudioData(await blob.arrayBuffer())
        const channels = decoded.numberOfChannels
        const mono = new Float32Array(decoded.length)
        for (let c = 0; c < channels; c++) { const data = decoded.getChannelData(c); for (let i = 0; i < mono.length; i++) mono[i] += data[i] / channels }
        const targetLength = Math.max(1, Math.round(decoded.duration * 16000))
        const ratio = decoded.sampleRate / 16000
        const out = new Float32Array(targetLength)
        for (let i = 0; i < targetLength; i++) {
          const pos = i * ratio; const i0 = Math.floor(pos); const i1 = Math.min(mono.length - 1, i0 + 1); const f = pos - i0
          out[i] = i0 < mono.length ? mono[i0] * (1 - f) + mono[i1] * f : 0
        }
        return encodeWav16k(out)
      } finally { try { await ac.close() } catch {} }
    }

    function createBrowserVoiceCapture() {
      let stream = null, recorder = null, chunks = [], aborted = false, onFailure = null
      function stopTracks() { if (stream) { for (const track of stream.getTracks()) { try { track.stop() } catch {} } stream = null } }
      async function start(onError) {
        onFailure = onError
        if (!navigator?.mediaDevices?.getUserMedia) { const e = new Error('microphone unavailable'); e.name = 'NotSupportedError'; throw e }
        if (typeof MediaRecorder !== 'function') { const e = new Error('MediaRecorder unavailable'); e.name = 'NotSupportedError'; throw e }
        stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, sampleRate: 16000, echoCancellation: false, noiseSuppression: false, autoGainControl: false } })
        chunks = []; aborted = false
        let options
        for (const mime of ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus']) {
          if (typeof MediaRecorder.isTypeSupported !== 'function' || MediaRecorder.isTypeSupported(mime)) { options = { mimeType: mime }; break }
        }
        recorder = options ? new MediaRecorder(stream, options) : new MediaRecorder(stream)
        recorder.ondataavailable = (event) => { if (event.data && event.data.size) chunks.push(event.data) }
        recorder.onerror = (event) => { stopTracks(); if (typeof onFailure === 'function') onFailure(event?.error ?? new Error('media recorder failed')) }
        recorder.start(250)
      }
      function stop() {
        return new Promise((resolve, reject) => {
          if (!recorder || recorder.state === 'inactive') { stopTracks(); resolve(new Uint8Array(0)); return }
          let settled = false
          recorder.onerror = (event) => { if (settled) return; settled = true; stopTracks(); reject(event?.error ?? new Error('media recorder failed')) }
          recorder.onstop = async () => {
            if (settled) return; settled = true
            try { const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }); stopTracks(); resolve(aborted || !blob.size ? new Uint8Array(0) : await blobToPcm16Wav(blob)) }
            catch (error) { stopTracks(); reject(error) }
          }
          try { recorder.stop() } catch (error) { if (!settled) { settled = true; stopTracks(); reject(error) } }
        })
      }
      function abort() { aborted = true; stopTracks(); chunks = []; try { if (recorder && recorder.state !== 'inactive') recorder.stop() } catch {} }
      return { start, stop, abort }
    }

    function createVoiceController(options = {}) {
      const getSpeech = typeof options.getSpeech === 'function' ? options.getSpeech : getSpeechApi
      const publish = () => { try { options.onState?.({ ...state }) } catch {} }
      const createCapture = typeof options.createCapture === 'function' ? options.createCapture : createBrowserVoiceCapture
      const now = typeof options.now === 'function' ? options.now : () => Date.now()
      let state = voiceInitialState(); let run = 0; let active = null; let tick = null; let cutoff = null
      const clearTimers = () => { if (tick !== null) { clearInterval(tick); tick = null } if (cutoff !== null) { clearTimeout(cutoff); cutoff = null } }
      const set = (patch) => { state = { ...state, ...patch }; publish() }

      async function start(field) {
        if (state.phase !== 'idle' && state.phase !== 'error') return false
        const n = ++run
        state = { ...voiceInitialState(), phase: 'checking', field }; publish()
        let speech = null
        try { speech = getSpeech() } catch {}
        if (!speech || typeof speech.catalog !== 'function' || typeof speech.transcribe !== 'function') { set({ phase: 'error', code: 'no-service' }); return false }
        try {
          const catalog = unwrapRemoteResult(await speech.catalog())
          if (n !== run) return false
          const picked = pickLocalVoiceProvider(catalog)
          if (!picked.ok) { set({ phase: 'error', code: picked.error, detail: String(picked.phase ?? '') }); return false }
          const limit = Math.max(1, Math.floor(Number(catalog.maxDurationSeconds) || 30))
          const maxAudio = Number.isFinite(Number(catalog.maxAudioBytes)) ? Number(catalog.maxAudioBytes) : Infinity
          const abort = new AbortController()
          let capture
          try { capture = createCapture() } catch (error) { set({ phase: 'error', code: voiceErrorCode(error) }); return false }
          const onFail = (error) => {
            if (n !== run || state.phase !== 'recording') return
            clearTimers(); try { abort.abort() } catch {}; active = null
            set({ phase: 'error', code: voiceErrorCode(error), detail: String(error?.message ?? error).slice(0, 120) })
            try { capture.abort?.() } catch {}
          }
          try { await capture.start(onFail) } catch (error) { try { capture.abort?.() } catch {}; if (n === run) set({ phase: 'error', code: voiceErrorCode(error), detail: String(error?.message ?? error).slice(0, 120) }); return false }
          if (n !== run) { try { capture.abort?.() } catch {}; return false }
          active = { token: n, field, speech, provider: picked.provider, abort, capture, limit, maxAudio, startedAt: now() }
          set({ phase: 'recording', seconds: 0, limitSeconds: limit })
          tick = setInterval(() => { if (n === run && active && state.phase === 'recording') { const seconds = Math.min(limit, (now() - active.startedAt) / 1000); if (Math.floor(seconds * 10) !== Math.floor(state.seconds * 10)) set({ seconds }) } }, 250)
          cutoff = setTimeout(() => { if (n === run && active && state.phase === 'recording') { state = { ...state, limited: true }; void finish() } }, limit * 1000)
          return true
        } catch (error) { if (n !== run) return false; set({ phase: 'error', code: voiceErrorCode(error, true), detail: String(error?.message ?? error).slice(0, 120) }); return false }
      }

      async function finish() {
        if (!active || state.phase !== 'recording') return false
        const rec = active; const n = rec.token
        clearTimers(); set({ phase: 'transcribing' })
        try {
          const wav = await rec.capture.stop()
          if (n !== run) return false
          const bytes = wav instanceof Uint8Array ? wav : new Uint8Array(wav ?? [])
          if (!bytes.length) { set({ phase: 'error', code: 'empty' }); return false }
          if (bytes.length > rec.maxAudio) { set({ phase: 'error', code: 'too-large' }); return false }
          const result = await rec.speech.transcribe({ audioBase64: bytesToBase64(bytes), providerId: VOICE_PROVIDER, language: VOICE_LANGUAGE }, rec.abort.signal)
          if (n !== run) return false
          const value = unwrapRemoteResult(result)
          const text = String(value?.text ?? '')
          if (!text.trim()) { set({ phase: 'error', code: 'empty' }); return false }
          state = { ...state, phase: 'preview', transcript: text, code: '', detail: '' }; active = null; publish(); return true
        } catch (error) { if (n !== run) return false; set({ phase: 'error', code: voiceErrorCode(error, true), detail: String(error?.message ?? error).slice(0, 120) }); return false }
        finally { if (n === run) { if (active === rec) active = null; clearTimers(); try { rec.capture?.abort?.() } catch {} } }
      }

      function cancel(reason = 'cancelled') {
        const was = Boolean(active) || ['checking', 'recording', 'transcribing', 'preview'].includes(state.phase)
        run++; clearTimers(); const old = active; active = null
        if (old) { try { old.abort.abort() } catch {}; try { old.capture?.abort?.() } catch {} }
        if (was) set({ ...voiceInitialState(), field: state.field, code: reason })
      }
      function discard() { if (state.phase === 'preview') { run++; set({ ...voiceInitialState(), field: state.field, code: 'discarded' }) } }
      function complete(code = 'inserted', detail = '') { if (state.phase === 'preview') { run++; set({ ...voiceInitialState(), field: state.field, code, detail: String(detail) }) } }
      function notice(code, detail = '') { if (state.phase === 'preview' || state.phase === 'error' || state.phase === 'idle') set({ code: String(code), detail: String(detail) }) }
      function clearNotice() { if ((state.phase === 'idle' || state.phase === 'error') && state.code) { state = voiceInitialState(); publish() } }
      function dispose() { run++; clearTimers(); const old = active; active = null; if (old) { try { old.abort.abort() } catch {}; try { old.capture?.abort?.() } catch {} } }
      return { start, stop: finish, cancel, discard, complete, notice, clearNotice, dispose, getState: () => state }
    }

    function GenesisPage(props) {
      const T = (key, vars) => translate(props.t, key, vars)
      const language = T('_lang') === 'en' ? 'en' : 'zh'
      const pageRef = useRef(null)

      const [boot, setBoot] = useState(null)
      const [records, setRecords] = useState([])
      const [presets, setPresets] = useState([])
      const [selectedId, setSelectedId] = useState(null)
      const [editor, setEditor] = useState('')
      const [prompt, setPrompt] = useState('')
      const [seed, setSeed] = useState(20261221)
      const [seedLocked, setSeedLocked] = useState(false)
      const [width, setWidth] = useState(1280)
      const [height, setHeight] = useState(720)
      const [ss, setSs] = useState(2)
      const [style, setStyle] = useState('none')
      const [fitMode, setFitMode] = useState(true)
      const [useExperience, setUseExperience] = useState(true)
      const [creationMode, setCreationMode] = useState('paint2d')
      const [presetId, setPresetId] = useState(null)
      const [ratingDraft, setRatingDraft] = useState(0)
      const [busy, setBusy] = useState(null)
      const [elapsed, setElapsed] = useState(0)
      const [loading, setLoading] = useState(true)
      const [fatal, setFatal] = useState(null)
      const [error, setError] = useState(null)
      const [notice, setNotice] = useState(null)
      const [voice, setVoice] = useState(voiceInitialState())
      const promptNormalRef = useRef(null)
      const promptAdvancedRef = useRef(null)
      const voiceRef = useRef(null)
      if (voiceRef.current === null) voiceRef.current = createVoiceController({ getSpeech: getSpeechApi, onState: setVoice })

      useEffect(() => {
        const c = voiceRef.current
        if (c && c.getState().phase !== 'idle' && c.getState().phase !== 'error') c.cancel('switched')
      }, [selectedId, language])
      useEffect(() => { if (busy !== null && voiceRef.current) voiceRef.current.cancel('switched') }, [busy])
      useEffect(() => () => { voiceRef.current?.dispose() }, [])

      async function chooseStyle(id) {
        setStyle(id) // user's explicit pick; the only post-boot writer
        try { await callHost({ action: 'style', style: id }) } catch { /* visible selection stays; server log surfaces later */ }
      }

      const selected = useMemo(() => records.find((item) => item.id === selectedId) ?? null, [records, selectedId])
      const parsedEditor = useMemo(() => {
        if (editor.trim() === '') return { ok: false, error: 'empty' }
        try { return { ok: true, value: JSON.parse(editor) } } catch (err) { return { ok: false, error: err?.message ?? String(err) } }
      }, [editor])
      const editorShape = useMemo(() => {
        if (!parsedEditor.ok || parsedEditor.value === null || typeof parsedEditor.value !== 'object' || Array.isArray(parsedEditor.value)) return null
        const value = parsedEditor.value
        const f = value.fit && typeof value.fit === 'object' ? value.fit : null
        return {
          width: Number.isInteger(f?.width) ? f.width : (value.canvas?.width ?? '—'),
          height: Number.isInteger(f?.height) ? f.height : (value.canvas?.height ?? '—'),
          layers: Array.isArray(value.layers) ? value.layers.length : 0,
        }
      }, [parsedEditor])

      const maxPrompt = boot?.limits?.maxPromptChars ?? 4000
      const plannerAvailable = boot?.planner?.available === true
      const engineReady = boot?.engine?.ready !== false

      function voiceStatusText(current) {
        switch (current.code) {
          case 'checking': return T('voice.checking')
          case 'recording': return T('voice.recording')
          case 'transcribing': return T('voice.transcribing')
          case 'no-service': return T('voice.noService')
          case 'no-provider': return T('voice.noProvider')
          case 'not-local': return T('voice.notLocal')
          case 'no-zh': return T('voice.noZh')
          case 'not-ready': return T('voice.notReady', { phase: current.detail || 'unprepared' })
          case 'permission': return T('voice.permission')
          case 'no-device': return T('voice.noDevice')
          case 'capture': return T('voice.capture')
          case 'too-large': return T('voice.tooLarge')
          case 'empty': return T('voice.empty')
          case 'disconnected': return T('voice.disconnected')
          case 'failed': return T('voice.failed')
          case 'too-long': return T('voice.tooLong', { max: current.detail || maxPrompt })
          case 'inserted': return T('voice.inserted', { count: current.detail || 0 })
          case 'discarded': return T('voice.discarded')
          case 'cancelled': return T('voice.cancelled')
          case 'switched': return T('voice.switched')
          default: return ''
        }
      }

      function insertVoiceTranscript() {
        const current = voiceRef.current?.getState?.()
        if (!current || current.phase !== 'preview' || !current.transcript) return
        const el = (current.field === 'advanced' ? promptAdvancedRef : promptNormalRef).current
        let start = prompt.length, end = prompt.length
        try {
          if (el && Number.isInteger(el.selectionStart)) { start = el.selectionStart; end = Number.isInteger(el.selectionEnd) ? el.selectionEnd : start }
        } catch {}
        const result = insertTranscript(prompt, start, end, current.transcript, maxPrompt)
        if (!result.ok) { voiceRef.current.notice(result.reason === 'too-long' ? 'too-long' : result.reason, String(maxPrompt)); return }
        setPrompt(result.value)
        voiceRef.current.complete('inserted', String(result.added))
        const applyCaret = () => { try { if (el && el.isConnected !== false) { el.focus(); el.setSelectionRange(result.caret, result.caret) } } catch {} }
        if (typeof requestAnimationFrame === 'function') requestAnimationFrame(applyCaret); else setTimeout(applyCaret, 0)
      }

      function renderVoiceControls(field) {
        const mine = voice.field === field
        const busyPhase = ['checking', 'recording', 'transcribing', 'preview'].includes(voice.phase)
        const allowStart = busy === null && (voice.phase === 'idle' || voice.phase === 'error')
        const active = mine && busyPhase
        const message = voiceStatusText(voice)
        const children = [
          h('div', { key: 'row', className: 'gs_voiceRow' },
            h('button', {
              type: 'button', className: 'gs_voiceMic', disabled: !allowStart,
              'aria-label': T('voice.start'), 'aria-pressed': mine && voice.phase === 'recording',
              title: T('voice.hint'), onMouseDown: (event) => event.preventDefault(),
              onClick: () => { if (allowStart) void voiceRef.current.start(field) },
            }, h('svg', { width: 17, height: 17, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
              h('rect', { x: 9, y: 3, width: 6, height: 11, rx: 3 }), h('path', { d: 'M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8' })),
              h('span', null, T('voice.start'))),
            h('span', { className: 'gs_voiceHint' }, T('voice.hint')),
            h('span', { className: 'gs_voiceHint' }, T('voice.localNote'))),
        ]
        if (active) {
          if (voice.phase === 'recording') {
            children.push(h('div', { key: 'panel', className: 'gs_voicePanel', role: 'status', 'aria-live': 'polite' },
              h('span', { className: 'gs_voiceDot' }), T('voice.recording'), ' ', h('span', { className: 'gs_voiceTime' }, `${Number(voice.seconds).toFixed(1)}s / ${voice.limitSeconds}s`),
              h('div', { className: 'gs_voiceActions' },
                h('button', { type: 'button', className: 'gs_btn', onClick: () => { void voiceRef.current.stop() } }, T('voice.stop')),
                h('button', { type: 'button', className: 'gs_btn', onClick: () => { voiceRef.current.cancel('cancelled') } }, T('voice.cancel')))))
          } else if (voice.phase === 'checking' || voice.phase === 'transcribing') {
            children.push(h('div', { key: 'panel', className: 'gs_voicePanel', role: 'status', 'aria-live': 'polite' },
              message,
              h('div', { className: 'gs_voiceActions' }, h('button', { type: 'button', className: 'gs_btn', onClick: () => { voiceRef.current.cancel('cancelled') } }, T('voice.cancel')))))
          } else if (voice.phase === 'preview') {
            children.push(h('div', { key: 'panel', className: 'gs_voicePanel', role: 'status', 'aria-live': 'polite' },
              h('strong', null, T('voice.preview')), ' · ', T('voice.count', { count: voice.transcript.length }),
              voice.limited ? h('div', { className: 'gs_voiceHint' }, T('voice.limited', { seconds: voice.limitSeconds })) : null,
              message ? h('div', { className: voice.code === 'too-long' ? 'gs_voiceError' : 'gs_voiceHint' }, message) : null,
              h('div', { className: 'gs_voicePreview' }, voice.transcript),
              h('div', { className: 'gs_voiceActions' },
                h('button', { type: 'button', className: 'gs_btn gs_btnPrimary', onMouseDown: (event) => event.preventDefault(), onClick: insertVoiceTranscript }, T('voice.insert')),
                h('button', { type: 'button', className: 'gs_btn', onClick: () => { voiceRef.current.discard() } }, T('voice.discard')))))
          }
        } else if (mine && message) {
          children.push(h('div', { key: 'notice', className: 'gs_voicePanel ' + (voice.phase === 'error' ? 'gs_voiceError' : ''), role: 'status', 'aria-live': 'polite' },
            message,
            h('div', { className: 'gs_voiceActions' }, h('button', { type: 'button', className: 'gs_btn gs_btnTiny', onClick: () => { voiceRef.current.clearNotice() } }, T('voice.dismiss')))))
        }
        return h('div', { className: 'gs_voice' }, ...children)
      }

      useEffect(() => {
        let cancelled = false
        const timeout = typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(60000) : undefined
        callHost({ action: 'bootstrap' }, timeout).then((value) => {
          if (cancelled) return
          setBoot(value)
          const initialRecords = Array.isArray(value.records) ? value.records : []
          setRecords(initialRecords)
          setPresets(Array.isArray(value.presets) ? value.presets : [])
          setStyle(typeof value.styleChoice === 'string' ? value.styleChoice : 'none')
          const d = value.defaults ?? {}
          setSeed(d.seed ?? 20261221)
          setWidth(d.width ?? 1280)
          setHeight(d.height ?? 720)
          setSs(d.supersample ?? 2)
          if (initialRecords.length > 0) {
            const first = initialRecords[0]
            setSelectedId(first.id)
            setPrompt(first.prompt ?? '')
            setRatingDraft(first.rating ?? 0)
            setPresetId(first.presetId ?? null)
            setUseExperience(first.useExperience !== false)
            setCreationMode(first.creationMode ?? first.gvl?.creationMode ?? '')
            if (first.gvl) {
              setEditor(prettyGvl(first.gvl))
              const c = first.gvl.canvas ?? {}
              const f = first.gvl.fit ?? {}
              if (Number.isInteger(first.gvl.seed)) setSeed(first.gvl.seed)
              if (Number.isInteger(f.width ?? c.width)) setWidth(f.width ?? c.width)
              if (Number.isInteger(f.height ?? c.height)) setHeight(f.height ?? c.height)
              if (c.supersample === 1 || c.supersample === 2) setSs(c.supersample)
              // Round 3: first-screen form opens in an HD frame matching this work's
              // aspect. The record itself is left untouched.
              const ar = Number(first.width ?? c.width ?? 1280) / Math.max(1, Number(first.height ?? c.height ?? 720))
              if (Math.abs(ar - 1) < .02) { setWidth(1024); setHeight(1024) }
              else if (ar < .8) { setWidth(720); setHeight(1280) }
              else { setWidth(1280); setHeight(720) }
            }
          } else if (value.starterGvl) {
            setEditor(prettyGvl(value.starterGvl))
            setPresetId('sunset')
            const c = value.starterGvl.canvas ?? {}
            if (Number.isInteger(value.starterGvl.seed)) setSeed(value.starterGvl.seed)
            if (Number.isInteger(c.width)) setWidth(c.width)
            if (Number.isInteger(c.height)) setHeight(c.height)
            if (c.supersample === 1 || c.supersample === 2) setSs(c.supersample)
            setWidth(d.width ?? 1280); setHeight(d.height ?? 720); setSs(d.supersample ?? 2)
          }
        }).catch((err) => {
          if (!cancelled) setFatal(err?.message ?? String(err))
        }).finally(() => {
          if (!cancelled) setLoading(false)
        })
        return () => { cancelled = true }
      }, [])

      useEffect(() => {
        if (busy === null) { setElapsed(0); return undefined }
        const started = Date.now()
        setElapsed(0)
        const timer = setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000)
        return () => clearInterval(timer)
      }, [busy])

      useEffect(() => {
        setRatingDraft(selected?.rating ?? 0)
      }, [selected?.id, selected?.rating])

      function upsertRecord(record) {
        setRecords((list) => {
          const index = list.findIndex((item) => item.id === record.id)
          if (index === -1) return [record, ...list]
          const copy = list.slice()
          copy[index] = record
          return copy
        })
      }

      function syncFromGvl(gvl) {
        const defaults = boot?.defaults ?? { seed: 20261221, width: 1280, height: 720, supersample: 2 }
        const c = gvl?.canvas ?? {}
        const f = gvl?.fit && typeof gvl.fit === 'object' ? gvl.fit : null
        setSeed(Number.isInteger(gvl?.seed) ? gvl.seed : defaults.seed)
        setWidth(Number.isInteger(f?.width) ? f.width : (Number.isInteger(c.width) ? c.width : defaults.width))
        setHeight(Number.isInteger(f?.height) ? f.height : (Number.isInteger(c.height) ? c.height : defaults.height))
        setSs(c.supersample === 1 || c.supersample === 2 ? c.supersample : defaults.supersample)
      }

      function applyRecord(record) {
        upsertRecord(record)
        setSelectedId(record.id)
        if (record.gvl) {
          setEditor(prettyGvl(record.gvl))
          syncFromGvl(record.gvl)
          setPrompt(record.prompt ?? '')
        } else if (typeof record.planningText === 'string' && record.planningText !== '') {
          setEditor(record.planningText)
        }
        setUseExperience(record.useExperience !== false)
        setCreationMode(record.creationMode ?? record.gvl?.creationMode ?? '')
        setPresetId(record.presetId ?? null)
        setRatingDraft(record.rating ?? 0)
      }

      function selectRecord(record) {
        if (busy !== null) return
        setSelectedId(record.id)
        setPrompt(record.prompt ?? '')
        setPresetId(record.presetId ?? null)
        setRatingDraft(record.rating ?? 0)
        setError(null)
        setNotice(null)
        if (record.gvl) {
          setEditor(prettyGvl(record.gvl))
          syncFromGvl(record.gvl)
        }
        else if (typeof record.planningText === 'string' && record.planningText !== '') setEditor(record.planningText)
        setUseExperience(record.useExperience !== false)
        setCreationMode(record.creationMode ?? record.gvl?.creationMode ?? '')
      }

      function formSettings() {
        const value = { seed: toWholeNumber(seed), width: toWholeNumber(width), height: toWholeNumber(height), supersample: toWholeNumber(ss) }
        if (!Number.isInteger(value.seed) || value.seed < 0 || value.seed > 2147483647) return { error: T('error.seed') }
        if (!Number.isInteger(value.width) || value.width < 64 || value.width > 1536
          || !Number.isInteger(value.height) || value.height < 64 || value.height > 1536) return { error: T('error.size') }
        if (value.supersample !== 1 && value.supersample !== 2) return { error: T('error.ss') }
        return { value }
      }

      async function runFlow(label, task) {
        if (busy !== null) return
        const controller = new AbortController()
        activeController = controller
        activeSignal = controller.signal
        setBusy(label)
        setError(null)
        setNotice(null)
        try {
          await task()
        } catch (err) {
          if (err?.record !== undefined) {
            upsertRecord(err.record)
            setSelectedId(err.record.id)
            if (err.record.gvl) {
              setEditor(prettyGvl(err.record.gvl))
              syncFromGvl(err.record.gvl)
            }
            else if (typeof err.record.planningText === 'string' && err.record.planningText !== '') setEditor(err.record.planningText)
          }
          if (err?.name === 'AbortError' || err?.code === 'ABORTED') setError(T('notice.cancelled'))
          else setError(T('error.prefix', { message: err?.message ?? String(err) }))
        } finally {
          if (activeController === controller) { activeController = null; activeSignal = null }
          setBusy(null)
        }
      }

      function onCancel() {
        if (activeController !== null) activeController.abort()
      }

      function onPlan() {
        if (busy !== null) return
        if (prompt.trim() === '') { setError(T('error.promptRequired')); return }
        if (prompt.trim().length > maxPrompt) { setError(T('error.promptTooLong', { count: prompt.trim().length, max: maxPrompt })); return }
        const form = formSettings()
        if (form.error !== undefined) { setError(form.error); return }
        runFlow('plan', async () => {
          const planPayload = {
            action: 'plan',
            prompt: prompt.trim(),
            ...form.value,
            style,
            fit: fitMode,
            useExperience,
            creationMode: creationMode || 'paint2d',
            skipRender: true,
          }
          let value
          try {
            value = await callHost(planPayload)
          } catch (err) {
            if (err?.code !== 'LEGACY_PAID_CONFIRM_REQUIRED') throw err
            if (!window.confirm(T('actions.legacyPaidConfirm'))) { setNotice(T('notice.cancelled')); return }
            value = await callHost({ ...planPayload, confirmLegacyPaid: true })
          }
          applyRecord(value.record)
          setPresetId(null)
          if (value.record.gvl && value.record.status !== 'done') {
            setNotice(T('notice.plannedDraft'))
            setBusy('render')
            const rendered = await callHost({
              action: 'render',
              gvl: value.record.gvl,
              prompt: prompt.trim(),
              ...form.value,
              recordId: value.record.id,
              style,
              fit: fitMode,
              useExperience,
              creationMode: creationMode || 'paint2d',
            })
            applyRecord(rendered.record)
            setNotice(T('notice.saved', { seconds: fmtSeconds(rendered.record.seconds) }))
          } else if (value.record.status === 'done') {
            setNotice(T('notice.saved', { seconds: fmtSeconds(value.record.seconds) }))
            if (value.record.gvl?.landscape && !seedLocked) setSeed(nextSeed(form.value.seed))
          }
        })
      }

      function onRenderCurrent() {
        if (busy !== null) return
        if (!parsedEditor.ok) { setError(T('error.editorJson', { message: parsedEditor.error })); return }
        const form = formSettings()
        if (form.error !== undefined) { setError(form.error); return }
        const payload = {
          action: 'render', gvl: parsedEditor.value, prompt: prompt.trim(), ...form.value,
          style, fit: fitMode, useExperience,
        }
        if (creationMode) payload.creationMode = creationMode
        if (selectedId !== null) payload.recordId = selectedId
        else if (presetId !== null) payload.presetId = presetId
        runFlow('render', async () => {
          const value = await callHost(payload)
          applyRecord(value.record)
          setNotice(T('notice.saved', { seconds: fmtSeconds(value.record.seconds) }))
        })
      }

      async function onLoadPreset(id) {
        if (busy !== null) return
        setBusy('preset')
        setError(null)
        setNotice(null)
        try {
          const value = await callHost({ action: 'preset', id })
          setEditor(prettyGvl(value.gvl))
          syncFromGvl(value.gvl)
          setPresetId(id)
          setSelectedId(null)
          setCreationMode(value.gvl?.creationMode ?? '')
          setPrompt('')
          setError(null)
          const meta = presets.find((item) => item.id === id)
          setNotice(T('notice.presetLoaded', {
            label: meta ? (language === 'en' ? meta.labelEn : meta.labelZh) : id,
            width: value.gvl?.canvas?.width ?? 0,
            height: value.gvl?.canvas?.height ?? 0,
            layers: Array.isArray(value.gvl?.layers) ? value.gvl.layers.length : 0,
          }))
        } catch (err) {
          setError(T('error.prefix', { message: err?.message ?? String(err) }))
        } finally {
          setBusy(null)
        }
      }

      function onRetryRecord(record) {
        if (busy !== null) return
        if (!record.gvl && !window.confirm(T('actions.retryPlanConfirm'))) return
        runFlow(record.gvl ? 'retry' : 'retry-plan', async () => {
          const value = await callHost({ action: 'retry', id: record.id })
          applyRecord(value.record)
          setNotice(T('notice.saved', { seconds: fmtSeconds(value.record.seconds) }))
        })
      }

      function onRollback(record, index) {
        if (busy !== null) return
        if (!window.confirm(T('actions.rollbackConfirm', { n: index + 1 }))) return
        runFlow('rollback', async () => {
          const value = await callHost({ action: 'rollback', id: record.id, version: index })
          applyRecord(value.record)
          setNotice(T('notice.rolledBack', { n: index + 1 }))
        })
      }

      function onSaveRating() {
        if (busy !== null || selected === null) return
        const value = toWholeNumber(ratingDraft)
        if (!Number.isInteger(value) || value < 0 || value > 100) { setError(T('rating.invalid')); return }
        runFlow('rate', async () => {
          const result = await callHost({ action: 'rate', id: selected.id, rating: value })
          upsertRecord(result.record)
          setNotice(T('notice.rated'))
        })
      }

      function onToggleFavorite() {
        if (busy !== null || selected === null) return
        runFlow('favorite', async () => {
          const result = await callHost({ action: 'favorite', id: selected.id, favorite: !selected.favorite })
          upsertRecord(result.record)
          setNotice(T('notice.favorited'))
        })
      }

      function onDelete() {
        if (busy !== null || selected === null) return
        if (!window.confirm(T('actions.deleteConfirm'))) return
        runFlow('delete', async () => {
          await callHost({ action: 'delete', id: selected.id })
          setRecords((list) => list.filter((item) => item.id !== selected.id))
          setSelectedId(null)
          setNotice(T('notice.deleted'))
        })
      }

      function onFormat() {
        if (busy !== null) return
        if (!parsedEditor.ok) { setError(T('error.editorJson', { message: parsedEditor.error })); return }
        setEditor(prettyGvl(parsedEditor.value))
        setError(null)
      }

      function onRestoreEditor() {
        if (busy !== null) return
        if (selected?.gvl) {
          setEditor(prettyGvl(selected.gvl))
          syncFromGvl(selected.gvl)
          setError(null)
        }
      }

      function stageLabel(stage) {
        if (typeof stage !== 'string' || stage === '') return '—'
        const key = `stage.${stage}`
        const text = T(key)
        return text === key ? stage : text
      }

      function versionReason(version) {
        if (version.reason === 'rollback') return T('versions.reason.rollback', { n: version.rollbackTo ?? '?' })
        const key = `versions.reason.${version.reason}`
        const text = T(key)
        return text === key ? String(version.reason ?? '—') : text
      }

      if (loading) {
        return h('div', { className: 'gs_page', 'data-dsh-plugin': 'dsh-genesis' },
          h('style', null, CSS + VOICE_CSS),
          h('div', { className: 'gs_loading' }, h('div', { className: 'gs_loadingBox' }, h(Spinner), h('span', null, T('loading')))))
      }

      if (fatal !== null) {
        return h('div', { className: 'gs_page', 'data-dsh-plugin': 'dsh-genesis' },
          h('style', null, CSS + VOICE_CSS),
          h('div', { className: 'gs_loading' },
            h('div', { className: 'gs_loadingBox', style: { flexDirection: 'column', alignItems: 'flex-start' } },
              h('p', { className: 'gs_notice gs_noticeError' }, T('error.prefix', { message: fatal })),
              h('button', { type: 'button', className: 'gs_btn', onClick: () => window.location.reload() }, T('retry')))))
      }

      const working = busy === 'plan' || busy === 'render' || busy === 'retry' || busy === 'retry-plan' || busy === 'rollback'
      const plannerModel = boot?.planner?.model ?? 'deepseek-flash'

      function renderWorking() {
        const titleKey = busy === 'plan' ? 'preview.workingPlan' : busy === 'retry-plan' ? 'preview.workingReplan' : 'preview.workingRender'
        const subKey = busy === 'plan' ? 'preview.workingPlanSub' : busy === 'retry-plan' ? 'preview.workingReplanSub' : 'preview.workingRenderSub'
        return h('div', { className: 'gs_working' },
          h('span', { className: 'gs_srOnly', role: 'status', 'aria-live': 'polite' }, T(titleKey)),
          h(Spinner),
          h('div', { 'aria-hidden': true },
            h('strong', null, T(titleKey)),
            h('p', { className: 'gs_hint' }, T(subKey)),
            h('p', { className: 'gs_workingTime' }, T('compose.busy', { elapsed }))),
          h('button', { type: 'button', className: 'gs_btn gs_btnTiny', onClick: onCancel }, T('actions.cancel')))
      }

      function renderPreviewBody(record) {
        const blocks = []
        if (record.status === 'error') {
          blocks.push(h('div', { className: 'gs_errorBox', key: 'error' },
            h('strong', null, T('history.failed')),
            h('p', null, record.error ?? '—'),
            record.errorStage ? h('p', { className: 'gs_meta' }, T('preview.errorStage', { stage: stageLabel(record.errorStage) })) : null))
          if (record.image) blocks.push(h('p', { className: 'gs_staleNote', key: 'stale' }, T('preview.stale')))
        }
        if (record.status === 'draft') {
          blocks.push(h('div', { className: 'gs_errorBox', key: 'draft' },
            h('strong', null, T('preview.draftTitle')),
            h('p', null, T('preview.draftBody'))))
        }
        if (record.image) {
          blocks.push(h('div', { className: 'gs_previewImageWrap', key: `image-${record.imageRev}` },
            h(SafeImage, {
              className: 'gs_previewImage', fallbackClassName: 'gs_previewImageFallback',
              fallback: T('preview.imageFailed'), src: recordImageUrl(record), alt: T('preview.imageAlt', { prompt: record.prompt ?? '' }),
            })))
        }
        blocks.push(h('p', { className: 'gs_promptText', key: 'prompt' }, record.prompt || '—'))
        blocks.push(h('div', { className: 'gs_metaRow', key: 'meta' },
          h('span', { className: 'gs_meta' }, T('preview.meta', {
            width: record.width, height: record.height, seed: record.seed, ss: record.supersample,
          })),
          h('span', { className: 'gs_meta' }, T('preview.seconds', { seconds: fmtSeconds(record.seconds) }))))
        {
          const styleId = record.style ?? record.gvl?.render_style ?? 'none'
          const entry = (boot?.styles ?? []).find((item) => item.id === styleId)
          const styleName = entry ? (language === 'en' ? entry.labelEn : entry.labelZh) : styleId
          blocks.push(h('p', { className: 'gs_meta', key: 'style' }, T('preview.styleLabel', { style: styleName })))
        }
        if (record.planner) {
          blocks.push(h('div', { className: 'gs_metaRow', key: 'planner' },
            h('span', { className: 'gs_meta' }, T('preview.planModel', {
              model: record.planner.model ?? plannerModel, seconds: fmtSeconds(record.planner.seconds),
            })),
            record.planner.usage
              ? h('span', { className: 'gs_meta' }, T('preview.tokens', {
                  input: record.planner.usage.inputTokens ?? '—',
                  output: record.planner.usage.outputTokens ?? '—',
                  total: record.planner.usage.totalTokens ?? '—',
                }))
              : h('span', { className: 'gs_meta' }, T('preview.noUsage'))))
        } else {
          blocks.push(h('p', { className: 'gs_meta', key: 'manual' }, T('preview.manual')))
        }
        if (Array.isArray(record.references) && record.references.length > 0) {
          const refHits = Array.isArray(record.referenceReport?.hits) ? record.referenceReport.hits : []
          blocks.push(h('div', { className: 'gs_meta', key: 'refs' }, T('preview.references'),
            h('ul', { style: { margin: '4px 0 0 18px', padding: 0 } },
              record.references.map((item, index) => {
                const hit = refHits.find((x) => x.id === item.id)
                const tags = Array.isArray(hit?.matchedTags) ? hit.matchedTags : []
                return h('li', { key: index },
                  T('preview.referenceItem', { kind: item.kind, title: item.title, id: item.id }),
                  tags.length > 0
                    ? h('span', null, ' · ' + T('preview.referenceHit', { tags: tags.join('、') }))
                    : (hit?.fallback === true ? h('span', null, ' · ' + T('preview.referenceFallback')) : null))
              }))),
            Array.isArray(record.referenceReport?.gaps) && record.referenceReport.gaps.length > 0
              ? h('p', { className: 'gs_meta', key: 'refgaps' }, T('preview.referenceGaps', { kinds: record.referenceReport.gaps.join(' / ') }))
              : null)
        } else if (record.useExperience === false) {
          blocks.push(h('p', { className: 'gs_meta', key: 'norefs' }, T('preview.noReferences')))
        }
        if (record.creationMode || record.creationModeReport) {
          const mm = record.creationMode || 'legacy'
          blocks.push(h('p', { className: 'gs_meta', key: 'creationmode' },
            T('preview.creationMode', { mode: T(`compose.creation.${mm}`) }) +
            (record.creationModeReport?.note ? ` · ${record.creationModeReport.note}` : '')))
        }
        if (record.suggestions?.applied === true && Array.isArray(record.suggestions.items)) {
          blocks.push(h('p', { className: 'gs_meta', key: 'suggestion' },
            T('preview.suggestionApplied', { n: record.suggestions.items.length })))
        }
        if (record.structureCheck?.required === true && record.structureCheck.satisfied === false) {
          blocks.push(h('p', { className: 'gs_notice gs_noticeWarn', role: 'status', key: 'structure' },
            T('preview.structureUnmet', { issues: (record.structureCheck.issueMessages ?? record.structureCheck.issues ?? []).join('；') })))
        }
        blocks.push(h('div', { className: 'gs_metaRow', key: 'dates' },
          h('span', { className: 'gs_meta' }, T('preview.created', { date: fmtDate(record.createdAt) })),
          h('span', { className: 'gs_meta' }, T('preview.updated', { date: fmtDate(record.updatedAt) }))))

        const actions = [
          h('button', {
            key: 'favorite', type: 'button', className: 'gs_btn gs_btnTiny',
            'aria-pressed': record.favorite === true, disabled: busy !== null,
            onClick: onToggleFavorite,
          }, record.favorite ? `★ ${T('actions.unfavorite')}` : `☆ ${T('actions.favorite')}`),
          h('button', {
            key: 'retry', type: 'button', className: 'gs_btn gs_btnTiny', disabled: busy !== null,
            onClick: () => onRetryRecord(record),
          }, record.status === 'error'
            ? (record.gvl ? T('actions.retryRender') : T('actions.retryPlanCost'))
            : T('actions.rerender')),
        ]
        if (record.image) {
          actions.push(h('a', {
            key: 'png', className: 'gs_btn gs_btnTiny',
            href: `${ROUTE}?download=png&id=${encodeURIComponent(record.id)}`,
            download: `genesis-${record.id}.png`,
          }, T('actions.exportPng')))
        }
        if (record.gvl) {
          actions.push(h('a', {
            key: 'gvl', className: 'gs_btn gs_btnTiny',
            href: `${ROUTE}?download=gvl&id=${encodeURIComponent(record.id)}`,
            download: `genesis-${record.id}.gvl.json`,
          }, T('actions.exportGvl')))
        }
        actions.push(h('button', {
          key: 'delete', type: 'button', className: 'gs_btn gs_btnTiny gs_btnDanger', disabled: busy !== null,
          onClick: onDelete,
        }, T('actions.delete')))
        blocks.push(h('div', { className: 'gs_actions', key: 'actions' }, actions))

        blocks.push(h('div', { className: 'gs_rating', key: 'rating' },
          h('span', { className: 'gs_ratingTitle' }, T('rating.title')),
          h('input', {
            type: 'range', className: 'gs_range', min: 0, max: 100, step: 1,
            value: Number.isFinite(Number(ratingDraft)) ? Number(ratingDraft) : 0,
            'aria-label': T('rating.title'), disabled: busy !== null,
            onChange: (event) => setRatingDraft(Number(event.target.value)),
          }),
          h('input', {
            type: 'number', className: 'gs_ratingNum', min: 0, max: 100, step: 1,
            value: ratingDraft, 'aria-label': `${T('rating.title')} 0–100`, disabled: busy !== null,
            onChange: (event) => setRatingDraft(event.target.value === '' ? '' : Number(event.target.value)),
          }),
          h('button', {
            type: 'button', className: 'gs_btn gs_btnTiny', disabled: busy !== null || !Number.isInteger(toWholeNumber(ratingDraft)) || Number(ratingDraft) === record.rating,
            onClick: onSaveRating,
          }, T('rating.save'))))
        blocks.push(h('p', { className: 'gs_hint', key: 'ratingHint' }, T('rating.hint')))

        if (Array.isArray(record.versions) && record.versions.length > 0) {
          const lastIndex = record.versions.length - 1
          blocks.push(h('hr', { className: 'gs_divider', key: 'vhr' }))
          blocks.push(h('div', { className: 'gs_card', key: 'versions', style: { padding: '10px', borderRadius: '12px' } },
            h('div', { className: 'gs_cardHead' },
              h('h3', { className: 'gs_cardTitle' }, T('versions.title')),
              h('p', { className: 'gs_cardSub' }, T('versions.hint'))),
            h('div', { className: 'gs_versions' },
              record.versions.map((version, index) => {
                const vc = version.gvl?.canvas ?? {}
                const current = index === lastIndex
                const meta = `${versionReason(version)} · ${T('versions.meta', {
                  width: vc.width ?? '—', height: vc.height ?? '—',
                  layers: Array.isArray(version.gvl?.layers) ? version.gvl.layers.length : 0,
                  date: fmtDate(version.at),
                })}`
                return h('div', { key: index, className: 'gs_version', 'data-current': current ? 'true' : 'false' },
                  h('div', { className: 'gs_versionMain' },
                    h('span', { className: 'gs_versionName' }, `v${index + 1}`, current ? h('small', null, T('versions.current')) : null),
                    h('span', { className: 'gs_versionMeta' }, meta)),
                  current ? null : h('button', {
                    type: 'button', className: 'gs_btn gs_btnTiny', disabled: busy !== null,
                    onClick: () => onRollback(record, index),
                  }, T('versions.restore')))
              }))))
        }
        return blocks
      }


      function renderHeader() {
        return           h('header', { className: 'gs_header' },
            h('div', { className: 'gs_brand' },
              h('div', { className: 'gs_markBox' }, h(GenesisMark, { size: 44 })),
              h('div', null,
                h('p', { className: 'gs_eyebrow' }, T('app.eyebrow')),
                h('h1', { className: 'gs_title' }, T('app.title')),
                h('p', { className: 'gs_subtitle' }, T('app.subtitle')))),
            h('div', { className: 'gs_headerRight' },
              h('span', { className: 'gs_pill gs_pillAccent' }, T('badge.gvl')),
              h('span', { className: 'gs_pill' }, h('span', { className: `gs_dot${engineReady ? '' : ' gs_dotOff'}`, 'aria-hidden': true }), engineReady ? T('badge.engine') : T('badge.engineOff')),
              h('span', { className: 'gs_pill' }, h('span', { className: `gs_dot${plannerAvailable ? '' : ' gs_dotOff'}`, 'aria-hidden': true }), plannerAvailable ? T('badge.planner', { model: plannerModel }) : T('badge.noLlm'))))
      }

      function renderComposeCard() {
        const styleOptions = Array.isArray(boot?.styles) && boot.styles.length > 0
          ? boot.styles
          : [{ id: 'none', labelZh: '原样', labelEn: 'Original' }]
        return               h('section', { className: 'gs_card', 'data-area': 'compose' },
                h('div', { className: 'gs_cardHead' },
                  h('h2', { className: 'gs_cardTitle' }, T('compose.title')),
                  h('p', { className: 'gs_cardSub' }, T('compose.subtitle'))),
                h('label', { className: 'gs_field' },
                  h('span', { className: 'gs_fieldTop' },
                    h('span', { className: 'gs_label' }, T('compose.promptLabel')),
                    h('span', { className: 'gs_hint' }, T('compose.promptCounter', { count: prompt.length, max: maxPrompt }))),
                  h('textarea', {
                    ref: promptAdvancedRef,
                    className: 'gs_textarea', value: prompt, rows: 4, disabled: busy !== null, maxLength: maxPrompt,
                    placeholder: T('compose.promptPlaceholder'),
                    'aria-label': T('compose.promptLabel'),
                    onChange: (event) => setPrompt(event.target.value),
                  })),
                renderVoiceControls('advanced'),
                h('div', { className: 'gs_params' },
                  h('label', { className: 'gs_param' },
                    h('span', { className: 'gs_label' }, T('compose.width')),
                    h('input', {
                      type: 'number', className: 'gs_input', min: 64, max: 1536, step: 1, value: width, disabled: busy !== null,
                      onChange: (event) => setWidth(event.target.value === '' ? '' : Number(event.target.value)),
                    })),
                  h('label', { className: 'gs_param' },
                    h('span', { className: 'gs_label' }, T('compose.height')),
                    h('input', {
                      type: 'number', className: 'gs_input', min: 64, max: 1536, step: 1, value: height, disabled: busy !== null,
                      onChange: (event) => setHeight(event.target.value === '' ? '' : Number(event.target.value)),
                    })),
                  h('div', { className: 'gs_param' },
                    h('span', { className: 'gs_label' }, T('compose.seed')),
                    h('input', {
                      type: 'number', className: 'gs_input', min: 0, max: 2147483647, step: 1, value: seed, disabled: busy !== null,
                      onChange: (event) => {
                        setSeed(event.target.value === '' ? '' : Number(event.target.value))
                        setSeedLocked(true)
                      },
                    }),
                    h('label', { className: 'gs_seedLock' },
                      h('input', {
                        type: 'checkbox', checked: seedLocked, disabled: busy !== null,
                        onChange: (event) => setSeedLocked(event.target.checked),
                      }),
                      h('span', null, T('compose.seedLock')))),
                  h('div', { className: 'gs_param gs_paramsWide' },
                    h('span', { className: 'gs_label' }, T('compose.sizeLabel')),
                    h('div', { className: 'gs_chips' },
                      [[960, 540, 'horizontal'], [960, 960, 'square'], [800, 450, 'compact']].map(([w, h2, id]) => h('button', {
                        key: id, type: 'button', className: 'gs_chip',
                        'aria-pressed': Number(width) === w && Number(height) === h2,
                        disabled: busy !== null,
                        onClick: () => { setWidth(w); setHeight(h2) },
                      }, T(`compose.size.${id}`, { width: w, height: h2 }))))),
                  h('label', { className: 'gs_param gs_paramsWide' },
                    h('span', { className: 'gs_label' }, T('compose.ss')),
                    h('select', {
                      className: 'gs_select', value: Number(ss), disabled: busy !== null,
                      onChange: (event) => setSs(Number(event.target.value)),
                    },
                      h('option', { value: 1 }, T('compose.ss1')),
                      h('option', { value: 2 }, T('compose.ss2')))),
                  h('div', { className: 'gs_param gs_paramsWide' },
                    h('span', { className: 'gs_label' }, T('compose.creation')),
                    h('div', { className: 'gs_chips' }, ['paint2d','assist3d','render3d'].map((id) => h('button', {
                      key: id, type: 'button', className: 'gs_chip',
                      'aria-pressed': creationMode === id, disabled: busy !== null,
                      onClick: () => setCreationMode(id),
                    }, T(`compose.creation.${id}`))))),
                  h('div', { className: 'gs_param gs_paramsWide' },
                    h('span', { className: 'gs_label' }, T('compose.style')),
                    h('div', { className: 'gs_chips' }, styleOptions.map((item) => h('button', {
                      key: item.id, type: 'button', className: 'gs_chip',
                      'aria-pressed': style === item.id, disabled: busy !== null,
                      onClick: () => chooseStyle(item.id),
                    }, language === 'en' ? item.labelEn : item.labelZh)))),
                  h('div', { className: 'gs_param gs_paramsWide' },
                    h('span', { className: 'gs_label' }, T('compose.fit')),
                    h('button', {
                      type: 'button', className: 'gs_chip', 'aria-pressed': fitMode, disabled: busy !== null,
                      onClick: () => setFitMode(!fitMode),
                    }, T(fitMode ? 'compose.fitOn' : 'compose.fitOff'))),
                  h('div', { className: 'gs_param gs_paramsWide' },
                    h('span', { className: 'gs_label' }, T('compose.experience')),
                    h('button', {
                      type: 'button', className: 'gs_chip', 'aria-pressed': useExperience, disabled: busy !== null,
                      onClick: () => setUseExperience(!useExperience),
                    }, T(useExperience ? 'compose.experienceOn' : 'compose.experienceOff'))),
                ),
                h('p', { className: 'gs_hint' }, T('compose.ssHint')),
                h('p', { className: 'gs_hint' }, T('compose.sizeHint')),
                h('p', { className: 'gs_hint' }, T('compose.styleHint')),
                h('p', { className: 'gs_hint' }, T('compose.creationHint')),
                h('p', { className: 'gs_hint' }, T('compose.experienceHint')),
                h('div', { className: 'gs_actions' },
                  h('button', {
                    type: 'button', className: 'gs_btn gs_btnPrimary', disabled: busy !== null, 'aria-busy': busy === 'plan',
                    onClick: onPlan,
                  }, busy === 'plan' ? h(Spinner) : null, busy === 'plan' ? T('compose.planning') : T('compose.plan')),
                  h('button', {
                    type: 'button', className: 'gs_btn', disabled: busy !== null, 'aria-busy': busy === 'render',
                    onClick: onRenderCurrent,
                  }, busy === 'render' ? h(Spinner) : null, busy === 'render' ? T('compose.rendering') : T('compose.render'))),
                h('p', { className: 'gs_hint' }, T('compose.planHint', { model: plannerModel })),
                h('p', { className: 'gs_hint' }, T('compose.renderHint')))
      }

      function renderPresetsCard() {
        return               h('section', { className: 'gs_card', 'data-area': 'presets' },
                h('div', { className: 'gs_cardHead' },
                  h('h2', { className: 'gs_cardTitle' }, T('presets.title')),
                  h('p', { className: 'gs_cardSub' }, T('presets.subtitle'))),
                presets.length === 0
                  ? h('p', { className: 'gs_hint' }, T('presets.unavailable'))
                  : h('div', { className: 'gs_presets' },
                      presets.map((preset) => h('button', {
                        key: preset.id, type: 'button', className: 'gs_preset',
                        'aria-pressed': selectedId === null && presetId === preset.id,
                        disabled: busy !== null,
                        title: preset.description || preset.name,
                        onClick: () => onLoadPreset(preset.id),
                      },
                        preset.thumbnail
                          ? h(SafeImage, { className: 'gs_presetImg', fallbackClassName: 'gs_presetImg gs_presetImgEmpty', fallback: '—', src: preset.thumbnail, alt: '', lazy: true })
                          : h('span', { className: 'gs_presetImg' }),
                        h('span', { className: 'gs_presetName' }, language === 'en' ? preset.labelEn : preset.labelZh),
                        h('span', { className: 'gs_presetMeta' }, `${preset.width}×${preset.height} · ${T('presets.layers', { n: preset.layerCount })}`)))))
      }

      function renderEditorCard() {
        return               h('section', { className: 'gs_card', 'data-area': 'editor' },
                h('div', { className: 'gs_cardHead' },
                  h('h2', { className: 'gs_cardTitle' }, T('editor.title')),
                  h('p', { className: 'gs_cardSub' }, T('editor.subtitle'))),
                h('div', { className: 'gs_editorBar' },
                  h('span', { className: `gs_editorInfo ${parsedEditor.ok ? 'gs_editorOk' : 'gs_editorBad'}` },
                    parsedEditor.ok
                      ? (editorShape !== null
                        ? T('editor.valid', editorShape)
                        : T('editor.valid', { width: '—', height: '—', layers: 0 }))
                      : T('editor.invalid', { message: parsedEditor.error })),
                  h('div', { className: 'gs_editorBtns' },
                    h('button', { type: 'button', className: 'gs_btn gs_btnTiny', disabled: busy !== null, onClick: onFormat }, T('editor.format')),
                    h('button', {
                      type: 'button', className: 'gs_btn gs_btnTiny', disabled: busy !== null || selected?.gvl == null,
                      onClick: onRestoreEditor,
                    }, T('editor.restore')))),
                h('textarea', {
                  className: 'gs_editor', value: editor, rows: 14, spellCheck: false, disabled: busy !== null,
                  placeholder: T('editor.placeholder'), 'aria-label': T('editor.title'),
                  onChange: (event) => setEditor(event.target.value),
                }),
                h('p', { className: 'gs_hint' }, T('editor.hint')))
      }

      function renderPreviewCard() {
        return               h('section', { className: 'gs_card gs_previewCard', 'data-area': 'preview' },
                h('div', { className: 'gs_cardHead gs_cardHeadRow' },
                  h('h2', { className: 'gs_cardTitle' }, T('preview.title')),
                  selected === null
                    ? null
                    : h('span', { className: 'gs_pill' }, selected.status === 'done' ? T('history.done') : T('history.failed'))),
                working ? renderWorking() : null,
                selected === null
                  ? h('div', { className: 'gs_empty' },
                      h('h3', null, T('preview.emptyTitle')),
                      h('p', null, T('preview.emptyBody')))
                  : h('div', { style: { display: 'flex', flexDirection: 'column', gap: '9px', minWidth: 0 } }, renderPreviewBody(selected)))
      }

      function renderHistoryCard() {
        return               h('section', { className: 'gs_card', 'data-area': 'history' },
                h('div', { className: 'gs_cardHead gs_cardHeadRow' },
                  h('h2', { className: 'gs_cardTitle' }, T('history.title')),
                  h('span', { className: 'gs_hint' }, T('history.count', { count: records.length }))),
                records.length === 0
                  ? h('div', { className: 'gs_empty' },
                      h('h3', null, T('history.emptyTitle')),
                      h('p', null, T('history.emptyBody')))
                  : h('div', { className: 'gs_hist' },
                      records.map((record) => h('button', {
                        key: record.id, type: 'button', className: 'gs_histItem', disabled: busy !== null,
                        'aria-pressed': record.id === selectedId,
                        onClick: () => selectRecord(record),
                      },
                        record.image
                          ? h(SafeImage, { className: 'gs_histImg', fallbackClassName: 'gs_histImg gs_histImgEmpty', fallback: '!', src: recordImageUrl(record), alt: '', lazy: true })
                          : h('span', { className: 'gs_histImg gs_histImgEmpty', 'aria-hidden': true }, record.status === 'error' ? '!' : '·'),
                        h('span', { className: 'gs_histBody' },
                          h('span', { className: 'gs_histPrompt' }, record.prompt || '—'),
                          h('span', { className: 'gs_histMeta' },
                            `${fmtDate(record.createdAt)} · ${record.width}×${record.height} · seed ${record.seed} · ${fmtSeconds(record.seconds)}s`),
                          record.status === 'error'
                            ? h('span', { className: 'gs_histErrorLine' }, T('history.error', { message: record.error ?? '' }))
                            : null),
                        h('span', { className: 'gs_histSide' },
                          record.favorite ? h('span', { className: 'gs_star', 'aria-label': 'favourite' }, '★') : null,
                          record.status === 'done'
                            ? h('span', { className: 'gs_histScore' }, T('history.rating', { value: record.rating ?? 0 }))
                            : h('span', { className: 'gs_histFailed' }, T('history.failed')))))))
      }

      function renderFooter() {
        return               h('div', { className: 'gs_footer', 'data-area': 'footer' },
                h('p', { className: 'gs_footerTitle' }, T('footer.unimplementedTitle')),
                h('p', null, T('footer.unimplemented')),
                h('p', null, T('footer.cost')),
                boot?.engine?.dataDir ? h('p', { className: 'gs_mono' }, T('footer.data', { dir: boot.engine.dataDir })) : null)
      }

      function renderSimpleStudio() {
        const samplePreset = presets.find((p) => p.id === 'snow_lake') ?? presets[0] ?? null
        const exampleUrl = samplePreset?.thumbnail ?? null
        const hasImage = Boolean(selected?.image)
        const shownPrompt = selected?.prompt ?? ''
        const shownError = error ?? (selected?.status === 'error' ? selected.error : null)
        const wide = Number.isFinite(Number(width)) && Number.isFinite(Number(height)) && Math.abs(Number(width) / Number(height) - 16 / 9) < 0.02
        const square = Number.isFinite(Number(width)) && Number.isFinite(Number(height)) && Math.abs(Number(width) / Number(height) - 1) < 0.02
        const tall = Number.isFinite(Number(width)) && Number.isFinite(Number(height)) && Math.abs(Number(width) / Number(height) - 9 / 16) < 0.02
        const generating = busy === 'plan' || busy === 'render' || busy === 'retry' || busy === 'retry-plan'
        const styleOptions = Array.isArray(boot?.styles) && boot.styles.length > 0
          ? boot.styles : [{ id: 'ink', labelZh: '水墨留白', labelEn: 'Ink wash' }]
        const styleLabel = (item) => language === 'en' ? item.labelEn : item.labelZh
        const currentStyle = styleOptions.find((item) => item.id === style) ?? styleOptions[0]
        const saveHref = hasImage && busy === null
          ? `${ROUTE}?download=png&id=${encodeURIComponent(selected.id)}` : null
        const aspect = (labelKey, sizeW, sizeH, pressed) => h('button', {
          type: 'button', className: 'gs_aspectBtn', 'aria-pressed': pressed, disabled: busy !== null,
          title: `${sizeW}×${sizeH}`,
          onClick: () => { setWidth(sizeW); setHeight(sizeH) },
        }, T(labelKey))

        function renderStylePicker() {
          return h('details', { className: 'gs_styleMenu' },
            h('summary', { className: 'gs_styleSummary', 'aria-label': `${T('studio.style')}: ${styleLabel(currentStyle)}` },
              currentStyle && styleThumbUrl(currentStyle.id)
                ? h(SafeImage, {
                    className: 'gs_styleThumb', fallbackClassName: 'gs_styleThumbFallback',
                    fallback: '', src: styleThumbUrl(currentStyle.id), alt: '',
                  })
                : null,
              h('span', { className: 'gs_styleName' }, styleLabel(currentStyle)),
              h('span', { className: 'gs_styleChev', 'aria-hidden': true }, '▾')),
            h('div', { className: 'gs_stylePanel' },
              styleOptions.map((item) => h('button', {
                key: item.id, type: 'button', className: 'gs_styleOption',
                'aria-pressed': item.id === style, disabled: busy !== null, 'data-style': item.id,
                onClick: (event) => {
                  chooseStyle(item.id)
                  const det = event?.currentTarget?.closest?.('details')
                  if (det) det.open = false
                },
              },
                h(SafeImage, {
                  className: 'gs_styleOptionImg', fallbackClassName: 'gs_styleThumbFallback',
                  fallback: '', src: styleThumbUrl(item.id), alt: '',
                }),
                h('span', { className: 'gs_styleOptionName' }, styleLabel(item))))))
        }

        return h('div', { className: 'gs_page gs_simplePage', ref: pageRef, 'data-dsh-plugin': 'dsh-genesis', 'data-dsh-part': 'genesis-studio' },
          h('style', null, CSS + VOICE_CSS),
          h('div', { className: 'gs_simple' },
            h('header', { className: 'gs_topbar' },
              h('div', { className: 'gs_titleWrap' },
                h('h1', { className: 'gs_room' }, T('studio.title')),
                h('p', { className: 'gs_tagline' }, T('studio.subtitle'))),
              h('details', { className: 'gs_histDetails' },
                h('summary', null, T('studio.history')),
                h('div', { className: 'gs_histBody' }, renderHistoryCard()))),
            h('div', { className: 'gs_hero' + (hasImage ? '' : ' gs_heroEmpty'), 'aria-live': 'polite' },
              hasImage
                ? h(SafeImage, {
                    key: `hero-${selected.id}-${selected.imageRev}`,
                    className: 'gs_heroImg', fallbackClassName: 'gs_heroFallback',
                    fallback: T('preview.imageFailed'), src: recordImageUrl(selected),
                    alt: T('preview.imageAlt', { prompt: shownPrompt }),
                  })
                : shownError === null && exampleUrl
                  ? h(SafeImage, {
                      className: 'gs_heroImg gs_heroExample', fallbackClassName: 'gs_heroFallback',
                      fallback: T('studio.empty'), src: exampleUrl, alt: T('studio.exampleLabel'),
                    })
                  : h('p', { className: 'gs_heroFallback' }, T('studio.empty')),
              hasImage || shownError !== null ? null : h('span', { className: 'gs_exampleTag' }, T('studio.exampleLabel'))),
            shownError !== null ? h('p', { className: 'gs_simpleError', role: 'alert' }, shownError) : null,
            h('section', { className: 'gs_composer', 'aria-label': T('studio.generate') },
              h('textarea', {
                ref: promptNormalRef,
                className: 'gs_composerInput', value: prompt, rows: 2, maxLength: maxPrompt,
                disabled: busy !== null, placeholder: T('studio.promptPlaceholder'),
                'aria-label': T('compose.promptLabel'),
                onChange: (event) => setPrompt(event.target.value),
                onKeyDown: (event) => {
                  const composing = Boolean(event.nativeEvent?.isComposing || event.isComposing || event.keyCode === 229)
                  if (event.key === 'Enter' && !event.shiftKey && !composing) { event.preventDefault(); onPlan() }
                },
              }),
              renderVoiceControls('normal'),
              h('div', { className: 'gs_composerBar' },
                renderStylePicker(),
                h('div', { className: 'gs_aspectGroup' },
                  h('span', { className: 'gs_qCaption' }, T('studio.aspect')),
                  h('div', { className: 'gs_aspects' },
                    aspect('studio.wide', 1280, 720, wide),
                    aspect('studio.square', 1024, 1024, square),
                    aspect('studio.tall', 720, 1280, tall))),
                saveHref !== null
                  ? h('a', { className: 'gs_qLink', href: saveHref, download: `genesis-${selected.id}.png` }, T('studio.save'))
                  : h('span', { className: 'gs_qLink gs_qLinkOff' }, T('studio.save')),
                h('span', { className: 'gs_qSpacer' }),
                generating ? h('button', { type: 'button', className: 'gs_cancelBtn', onClick: onCancel }, T('actions.cancel')) : null,
                h('button', {
                  type: 'button', className: 'gs_generateBtn', disabled: busy !== null || prompt.trim() === '',
                  'aria-busy': generating, onClick: onPlan,
                }, generating ? h(Spinner) : null, generating ? T('studio.generating') : T('studio.generate')))),
            h('details', { className: 'gs_advDetails' },
              h('summary', null, T('studio.advanced')),
              h('div', { className: 'gs_moreBody' },
                !plannerAvailable ? h('p', { className: 'gs_notice gs_noticeWarn', role: 'status' }, T('notice.llmOff')) : null,
                boot.engine?.ready === false ? h('p', { className: 'gs_notice gs_noticeWarn', role: 'status' }, T('notice.engineOff', { probe: boot.engine?.probe ?? 'unknown' })) : null,
                boot?.recovery ? h('p', { className: 'gs_notice gs_noticeWarn', role: 'status' }, T('notice.stateCorrupt', { file: boot.recovery.quarantineFile ?? 'state.json' })) : null,
                notice !== null ? h('p', { className: 'gs_notice gs_noticeOk', role: 'status' }, notice) : null,
                renderComposeCard(), renderPresetsCard(), renderEditorCard(), renderPreviewCard(), renderFooter()))))
      }

      return renderSimpleStudio()
    }

    function apply(ctx) {
      voiceOwnerCtx = ctx
      ctx.effect(() => ctx.locale.register(NS, { zh, en }), 'dsh-genesis: locale dictionaries')
      ctx.effect(() => () => { if (voiceOwnerCtx === ctx) voiceOwnerCtx = null }, 'dsh-genesis: voice context cleanup')
      const t = ctx.locale.bind(NS)

      ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
        name: 'sidebar.panellist',
        id: 'genesis',
        order: 38,
        label: () => t('nav'),
      }, SidebarIcon))

      ctx.slots.inject('main', () => ctx.slots.register({
        name: 'main',
        key: 'genesis',
        locale: NS,
      }, GenesisPage))
    }

    return {
      inject: ['slots', 'locale'],
      apply,
      __test: { voice: { createVoiceController, insertTranscript, pickLocalVoiceProvider, encodeWav16k, bytesToBase64, voiceInitialState } },
    }
  },
})
