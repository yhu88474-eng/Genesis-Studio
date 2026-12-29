// Render via the actual host service with an isolated data store and no LLM.
import { execFileSync } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'
import { GenesisService } from '../dsh-genesis/lib/service.js'

const workspaceDir = fileURLToPath(new URL('../', import.meta.url))
const dataDir = await mkdtemp(path.join(tmpdir(), 'genesis-gallery-'))
const compare = `
import io, sys
from PIL import Image, ImageChops, ImageStat
with Image.open(io.BytesIO(sys.stdin.buffer.read())) as preview, Image.open(sys.argv[1]) as result:
    if preview.size != result.size:
        sys.exit(f"Dimensions changed: {preview.size} -> {result.size}")
    diff = ImageChops.difference(preview.convert("RGB"), result.convert("RGB"))
    if diff.getbbox() is not None:
        sys.exit(f"RGB mismatch at {diff.getbbox()}, mean absolute error {ImageStat.Stat(diff).mean}")
    print(f"{result.width} x {result.height} RGB match")
`

try {
  const ctx = {
    get(name) {
      if (name === 'workingDirectory') return { defaultDirectory: workspaceDir }
    },
  }
  const svc = new GenesisService(ctx, { workspaceDir, dataDir })
  const boot = await svc.bootstrap()
  assert.equal(boot.engine.ready, true, 'Set GENESIS_PYTHON to a Python executable with NumPy and Pillow')
  assert.equal(boot.planner.available, false)
  assert.equal(boot.presets.length, 8)
  for (const { id } of boot.presets) {
    const { gvl } = await svc.loadPreset(id)
    const rec = await svc.render({ gvl })
    assert.equal(rec.status, 'done', id)
    assert.equal(rec.planner, null)
    const { data } = await svc.readPresetImage(id)
    const result = execFileSync(process.env.GENESIS_PYTHON || 'python3',
      ['-B', '-c', compare, path.join(dataDir, rec.image)],
      { input: data, encoding: 'utf8' })
    console.log(id, result.trim())
  }
} finally {
  await rm(dataDir, { recursive: true, force: true })
}
