// The scalar export stays in JS. Only the declared array export is switchable.
import {createRequire} from 'node:module'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import * as original from './__SOURCE__'
export {__POINT__} from './__SOURCE__'

const require = createRequire(import.meta.url)
let active = null
let calls = 0
export function enable() {
  const result = JSON.parse(readFileSync(new URL('./result.json', import.meta.url)))
  for (const [name, hash] of [['build.json', result.build_sha256], ['challenge.json', result.challenge_sha256]]) {
    const bytes = readFileSync(new URL('./' + name, import.meta.url))
    if (createHash('sha256').update(bytes).digest('hex') !== hash) throw Error('Changed ' + name)
  }
  if (result.status !== 'compatible' || result.decision !== 'candidate' || result.rollback !== 'compatible')
    throw Error('The study retained JavaScript')
  enableForComparison()
}
// Development checker only. It has to run the candidate before the decision exists.
export function enableForComparison() {
  const expected = JSON.parse(readFileSync(new URL('./build.json', import.meta.url)))
  for (const [file, hash] of Object.entries(expected.sha256)) {
    const bytes = readFileSync(new URL('./' + file, import.meta.url))
    if (createHash('sha256').update(bytes).digest('hex') !== hash) throw Error('Changed ' + file)
  }
  active = require('./region.node')
}
export function rollback() { active = null }
export function nativeCalls() { return calls }
export function __FRAME__(values) {
  if (!active) return original.__FRAME__(values)
  if (!(values instanceof Float64Array) || Object.getPrototypeOf(values) !== Float64Array.prototype ||
      Object.hasOwn(values,'map') || Object.hasOwn(values,'constructor') ||
      !(values.buffer instanceof ArrayBuffer) || values.buffer.resizable || values.buffer.detached) {
    throw TypeError('Expected a fixed Float64Array')
  }
  calls++
  return active(values)
}
