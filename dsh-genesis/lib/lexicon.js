// Local vocabulary keeps Chinese prompts usable regardless of the display language.
import { readFileSync } from 'node:fs'

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'))
export const zh = read('../locale/terms/zh.json')
// Older clients still read labelZh from bootstrap. An optional UI pack
// must never prevent startup or the recovery to English.
function compatibilityLabels() {
  try {
    const pack = read('../locale/zh.json')
    if (pack.messages?._lang === 'zh') return pack.messages
  } catch { /* Only the translated labels are optional. */ }
  return read('../locale/en.json').messages
}
export const zhLabels = compatibilityLabels()
