// Additional development baseline. Matches only the checked-in intensity example.
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {createRequire} from 'node:module'
import {cpuUsage, hrtime, memoryUsage} from 'node:process'
import {createHash} from 'node:crypto'

const [directory, kind] = process.argv.slice(2)
const file = name => resolve(directory, name)
const read = name => JSON.parse(readFileSync(file(name), 'utf8'))
const module = name => import(pathToFileURL(file(name)))
const cases = read('challenge.json')
const build = read('build.json')
const original = await module(build.source)
if (build.point !== 'intensity' || build.frame !== 'frame') throw Error('Use the sensor example')
if (!['map', 'loop', 'rust'].includes(kind)) throw Error('Unknown benchmark side')

function indexed(input) {
  const output = new Float64Array(input.length)
  for (let i = 0; i < input.length; i++) {
    output[i] = Math.abs((input[i] - 0.125) * 2.5)
  }
  return output
}

const adapter = kind === 'rust' ? await module('adapter.mjs') : null
adapter?.enableForComparison()
const native = adapter ? createRequire(import.meta.url)(file('region.node')) : null
const invoke = kind === 'map' ? original.frame : kind === 'loop' ? indexed : adapter.frame
const samples = cases.map(({values, repeat = 1}) => {
  const input = new Float64Array(values.length * repeat)
  for (let i = 0; i < input.length; i++) {
    const x = values[i % values.length]
    input[i] = typeof x === 'number' ? x : ({nan:NaN,'+inf':Infinity,'-inf':-Infinity})[x.$float]
  }
  return input
})
const hash = x => createHash('sha256').update(Buffer.from(x.buffer,x.byteOffset,x.byteLength)).digest('hex')
const saved = samples.map(hash)
function check() {
  return samples.map((input, i) => {
    const reference = original.frame(input)
    const actual = invoke(input)
    if (Object.getPrototypeOf(actual) !== Float64Array.prototype ||
        actual.buffer === input.buffer || actual.length !== reference.length ||
        !actual.every((x,j) => Object.is(x,reference[j])) || saved[i] !== hash(input)) {
      throw Error('Different values, shape, aliasing or mutation')
    }
    return hash(Float64Array.from(actual,x=>Number.isNaN(x) ? NaN : x))
  })
}
const observations = check()
let checksum = 0
const passes = Math.ceil(1000000 / samples.reduce((n,x) => n + x.length, 0))
const pass = () => {
  for (const x of samples) {
    const result = invoke(x)
    checksum += result.length + (result[result.length-1] > 0 ? 1 : 0)
  }
}
for (let i = 0; i < 5; i++) pass()
const cpu=cpuUsage(), start=hrtime.bigint()
for (let i = 0; i < passes; i++) pass()
const elapsed=Number(hrtime.bigint()-start), used=cpuUsage(cpu)
if (JSON.stringify(check()) !== JSON.stringify(observations)) throw Error('Post-timing divergence')
const abi = native?.count() ?? 0
if (native && (abi !== (passes+7)*samples.length || abi !== adapter.nativeCalls())) {
  throw Error('Unverified native path')
}
adapter?.rollback()
if (JSON.stringify(check()) !== JSON.stringify(observations) || (native && native.count() !== abi)) {
  throw Error('Rollback divergence')
}
console.log(JSON.stringify({side:kind, passes, checksum, observations, abi, elapsed_ns:elapsed,
  cpu_ns:(used.user+used.system)*1000, rss_bytes:memoryUsage().rss}))
