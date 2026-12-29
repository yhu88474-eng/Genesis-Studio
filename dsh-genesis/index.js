import { readFile } from 'node:fs/promises'
const languages = new Set(['en', 'fr', 'es', 'hi', 'zh'])
/**
 * Genesis host half. It contributes one authenticated exact HTTP route,
 * `/api/genesis`, used by the Genesis Studio sidebar page:
 *  - POST JSON actions (language, bootstrap, plan, render, retry, rollback, rate,
 *    favorite, delete, preset);
 *  - GET assets (record image, preset thumbnail, PNG/GVL downloads).
 *
 * All planning goes through the Host's `ctx.llm.stream` (the configured
 * DeepSeek account model). Rendering always goes through the local
 * `genesis_engine` (numpy + Pillow). No external image AI is called.
 */
import { GenesisService, ROUTE_PATH, errorInfo } from './lib/service.js'

export const inject = ['connection']

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  })
}

function errorResponse(error, status = 200) {
  const body = { ok: false, error: errorInfo(error) }
  if (error?.record !== undefined) body.record = error.record
  return jsonResponse(body, status)
}

async function readJsonBody(request) {
  let payload
  try {
    payload = await request.json()
  } catch {
    throw new Error('Request body is not valid JSON.')
  }
  if (payload === null || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('Request body must be a JSON object.')
  }
  return payload
}

function asAttachment(response, filename) {
  const headers = new Headers(response.headers)
  headers.set('content-disposition', `attachment; filename="${filename}"`)
  headers.set('cache-control', 'private, no-store')
  return new Response(response.body, { status: response.status, headers })
}

export function createGenesisRouteHandler(service) {
  return async function handle(request) {
    const url = new URL(request.url)

    if (request.method === 'GET' || request.method === 'HEAD') {
      try {
        const asset = url.searchParams.get('asset')
        const download = url.searchParams.get('download')
        const id = url.searchParams.get('id') ?? ''
        if (asset === 'preset') {
          const { data, mediaType } = await service.readPresetImage(id)
          return new Response(data, {
            status: 200,
            headers: {
              'content-type': mediaType,
              'content-length': String(data.length),
              'cache-control': 'private, max-age=300',
            },
          })
        }
        if (asset === 'style') {
          const { data } = await service.readStyleThumb(id)
          return new Response(data, {
            status: 200,
            headers: { 'content-type': 'image/png', 'content-length': String(data.length), 'cache-control': 'private, max-age=300' },
          })
        }
        if (asset === 'image') {
          const { data } = await service.readRecordImage(id)
          return new Response(data, {
            status: 200,
            headers: {
              'content-type': 'image/png',
              'content-length': String(data.length),
              'cache-control': 'private, no-store',
            },
          })
        }
        if (download === 'png') {
          const file = await service.downloadRecord(id, 'png')
          return asAttachment(new Response(file.data, {
            status: 200,
            headers: { 'content-type': file.mediaType, 'content-length': String(file.data.length) },
          }), file.filename)
        }
        if (download === 'gvl') {
          const file = await service.downloadRecord(id, 'gvl')
          return asAttachment(new Response(file.text, {
            status: 200,
            headers: { 'content-type': file.mediaType },
          }), file.filename)
        }
        if (download === 'ora') {
          const file = await service.downloadRecord(id, 'ora')
          return asAttachment(new Response(file.data, {
            status: 200,
            headers: { 'content-type': file.mediaType, 'content-length': String(file.data.length) },
          }), file.filename)
        }
        return jsonResponse({ ok: false, error: { code: 'NOT_FOUND', message: 'Unknown GET request.' } }, 404)
      } catch (error) {
        return errorResponse(error, error?.code === 'NOT_FOUND' ? 404 : 400)
      }
    }

    if (request.method !== 'POST') {
      return new Response('method not allowed', { status: 405 })
    }

    let payload
    try {
      payload = await readJsonBody(request)
    } catch (error) {
      return errorResponse({ code: 'BAD_REQUEST', message: error.message })
    }

    try {
      switch (payload.action) {
        case 'language': {
          if (!languages.has(payload.id)) return errorResponse({ code: 'BAD_LANGUAGE', message: 'Unsupported language.' }, 400)
          const url = new URL('./locale/' + payload.id + '.json', import.meta.url)
          const { messages } = JSON.parse(await readFile(url, 'utf8'))
          return jsonResponse({ ok: true, value: messages })
        }
        case 'bootstrap':
          return jsonResponse({ ok: true, value: await service.bootstrap() })
        case 'preset':
          return jsonResponse({ ok: true, value: await service.loadPreset(payload.id) })
        case 'style':
          return jsonResponse({ ok: true, value: await service.setStyleChoice(payload.style) })
        case 'plan':
          return jsonResponse({ ok: true, value: { record: await service.plan({ ...payload, signal: request.signal }) } })
        case 'render':
          return jsonResponse({ ok: true, value: { record: await service.render({ ...payload, signal: request.signal }) } })
        case 'retry':
          return jsonResponse({ ok: true, value: { record: await service.retry(payload.id) } })
        case 'rollback':
          return jsonResponse({ ok: true, value: { record: await service.rollback(payload.id, payload.version) } })
        case 'rate':
          return jsonResponse({ ok: true, value: { record: await service.rate(payload.id, payload.rating) } })
        case 'favorite':
          return jsonResponse({ ok: true, value: { record: await service.favorite(payload.id, payload.favorite) } })
        case 'delete':
          return jsonResponse({ ok: true, value: await service.delete(payload.id) })
        default:
          return errorResponse({ code: 'BAD_ACTION', message: `Unknown action ${JSON.stringify(payload.action)}.` })
      }
    } catch (error) {
      return errorResponse(error, 200)
    }
  }
}

export function apply(ctx, config = {}) {
  // Real plugin defaults are tuned for the DeepSeek adapter's reasoning
  // behaviour; unit tests construct the service directly and keep the
  // historical 6000-token default.
  const service = new GenesisService(ctx, {
    ...config,
    maxTokens: config.maxTokens ?? 20000,
    reasoningEffort: config.reasoningEffort ?? 'off',
  })
  ctx.effect(() => {
    const dispose = ctx.connection.fetch.register({
      path: ROUTE_PATH,
      methods: ['GET', 'POST'],
      requestBody: 'buffered',
      fetch: createGenesisRouteHandler(service),
    })
    return () => { void Promise.resolve(dispose()).catch(() => {}) }
  }, 'dsh-genesis: Genesis Studio route, GVL planning and local renderer')
  return service
}

export const __test = { createGenesisRouteHandler, ROUTE_PATH }
