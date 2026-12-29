"""Run in a clean copy. The checks use no DeepSeek account or browser."""
from pathlib import Path
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'project-genesis'
CLIENT = ROOT / 'dsh-genesis'


def main():
    from PIL import Image
    sys.path.insert(0, str(ENGINE / 'src'))
    from genesis_engine.core import render_gvl, validate_gvl

    presets = sorted((ENGINE / 'experiments' / 'phase4').glob('*/scene.gvl.json'))
    if len(presets) != 8:
        raise RuntimeError(f'Expected eight presets, found {len(presets)}')
    for path in presets:
        spec = json.loads(path.read_text(encoding='utf-8'))
        if not validate_gvl(spec)['ok']:
            raise RuntimeError(f'Validation failed for {path.name}')
        with Image.open(path.with_name('out_final.png')) as image:
            image.verify()
    print('Validated 8 scenes and their PNG previews.', flush=True)
    sunset = ENGINE / 'experiments/phase4/03_sunset_ocean/scene.gvl.json'
    spec = json.loads(sunset.read_text(encoding='utf-8'))
    pixels, _ = render_gvl(spec)
    if pixels.shape[:2] != (540, 960) or pixels.std() < 1:
        raise RuntimeError('Unexpected dimensions or blank sunset')
    check = io.BytesIO()
    Image.fromarray(pixels).save(check, format='PNG')
    check.seek(0)
    with Image.open(check) as im:
        im.verify()
    print('Rendered a nonblank 960 × 540 PNG from the sunset scene.', flush=True)

    env = dict(os.environ, GENESIS_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE='1',
               GENESIS_WORKSPACE=str(ROOT), PYTHONPATH=str(ENGINE / 'src'))
    node = shutil.which('node')
    if not node:
        raise SystemExit('Node.js is required for the plugin tests. Check PATH.')
    with tempfile.TemporaryDirectory(prefix='genesis-qa-') as scratch:
        env.update(TMPDIR=scratch, TEMP=scratch, TMP=scratch)
        subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests'],
                       cwd=ENGINE, env=env, check=True)
        tests = sorted((CLIENT / 'test').glob('*.test.mjs'))
        if not tests:
            raise RuntimeError('No plugin tests found')
        subprocess.run([node, '--test', '--test-concurrency=1', *map(str, tests)],
                       cwd=CLIENT, env=env, check=True)


if __name__ == '__main__':
    main()
