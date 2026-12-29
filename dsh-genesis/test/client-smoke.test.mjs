import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import vm from 'node:vm'

test('client module registers dictionaries, a sidebar launcher and a main page', async () => {
  const source = await readFile(new URL('../client.js', import.meta.url), 'utf8')
  let loaded
  const context = {
    window: { __ModuleLoader__: { load(definition) { loaded = definition } } },
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    Intl,
  }
  vm.runInNewContext(source, context, { filename: 'client.js' })
  assert.equal(loaded.id, 'dsh-genesis')

  const fakeReact = {
    createElement(type, props, ...children) { return { type, props: props ?? {}, children } },
    useEffect() {},
    useMemo(fn) { return fn() },
    useRef(value) { return { current: value } },
    useState(value) { return [typeof value === 'function' ? value() : value, () => {}] },
  }
  const plugin = loaded.factory((name) => {
    if (name === 'react') return fakeReact
    throw new Error(`unexpected browser module: ${name}`)
  })
  assert.deepEqual([...plugin.inject].sort(), ['locale', 'slots'])

  const dictionaries = {}
  const registrations = []
  const ctx = {
    effect(callback) { return callback() },
    locale: {
      register(namespace, values) {
        assert.equal(namespace, 'genesis')
        assert.equal(values.zh, undefined)
        dictionaries.en = values.en
        return () => {}
      },
      bind() { return (key) => key },
    },
    slots: {
      inject(_name, callback) { return callback() },
      register(options, component) {
        registrations.push({ options, component })
        return () => {}
      },
    },
  }
  plugin.apply(ctx)
  const fields = (s) => (s.match(/\{[\w.]+\}/g) || []).sort()
  for (const id of ['en', 'fr', 'zh', 'es', 'hi']) {
    const { messages } = JSON.parse(await readFile(new URL('../locale/' + id + '.json', import.meta.url), 'utf8'))
    assert.equal(messages._lang, id)
    assert.deepEqual(Object.keys(messages).sort(), Object.keys(dictionaries.en).sort())
    for (const [key, value] of Object.entries(messages)) {
      assert.ok(typeof value === 'string' && value.trim(), id + ' ' + key)
      assert.deepEqual(fields(value), fields(dictionaries.en[key]), id + ' ' + key)
      if (id === 'en') assert.equal(value, dictionaries.en[key], key)
    }
    if (id === 'zh') dictionaries.zh = messages
  }

  assert.deepEqual(Object.keys(dictionaries.zh).sort(), Object.keys(dictionaries.en).sort())
  assert.ok(Object.keys(dictionaries.zh).length > 80)
  for (const key of ['app.title', 'compose.plan', 'editor.title', 'preview.title', 'history.title', 'footer.unimplemented']) {
    assert.equal(typeof dictionaries.en[key], 'string')
    assert.equal(typeof dictionaries.zh[key], 'string')
  }
  assert.match(dictionaries.en['footer.unimplemented'], /inpainting/i)
  assert.notEqual(dictionaries.zh['footer.unimplemented'], dictionaries.en['footer.unimplemented'])
  assert.equal(dictionaries.en._lang, 'en')
  assert.equal(dictionaries.zh._lang, 'zh')
  assert.equal(dictionaries.en.nav, 'Genesis Studio')
  assert.notEqual(dictionaries.zh.nav, dictionaries.en.nav)
  for (const key of ['preview.workingReplan', 'preview.workingReplanSub', 'stage.validate', 'preview.imageFailed', 'error.promptTooLong', 'notice.stateCorrupt']) {
    assert.equal(typeof dictionaries.en[key], 'string', `missing en ${key}`)
    assert.equal(typeof dictionaries.zh[key], 'string', `missing zh ${key}`)
    assert.notEqual(dictionaries.zh[key], dictionaries.en[key])
  }
  // Code-level guards for the reviewed UX defects (layout order, length-cap input, missing-image fallback, retry label branch).
  assert.match(source, /maxLength: maxPrompt/)
  assert.match(source, /'data-area': 'preview'/)
  assert.match(source, /data-area="preview"\] \{ order: 2; \}/)
  assert.match(source, /record\.gvl \? 'retry' : 'retry-plan'/)
  assert.match(source, /function SafeImage/)
  assert.match(source, /onError: \(\) => setFailed\(true\)/)
  assert.match(source, /dsw-focus-ring-color/)

  const sidebar = registrations.find((entry) => entry.options.name === 'sidebar.panellist')
  const main = registrations.find((entry) => entry.options.name === 'main')
  assert.equal(sidebar.options.id, 'genesis')
  assert.equal(main.options.key, 'genesis')
  assert.equal(main.options.locale, 'genesis')
  assert.equal(typeof sidebar.options.label, 'function')
  assert.equal(typeof main.component, 'function')
  assert.equal(sidebar.options.label(), 'Genesis Studio')

  // The initial (loading) render must not throw. Hooks are fakes and effects do not run.
  const element = main.component({ t: (key) => key })
  assert.equal(element.type, 'div')
  assert.equal(element.props['data-dsh-plugin'], 'dsh-genesis')
  const serialized = JSON.stringify(element, (key, value) => (key === 'ref' ? undefined : value))
  assert.match(serialized, /gs_loading/)
})
