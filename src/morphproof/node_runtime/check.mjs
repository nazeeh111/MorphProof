// CLI entry point for one fresh Node process. Only pure two-function modules are accepted.
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {hrtime, memoryUsage, cpuUsage} from 'node:process'
import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'

const mode = process.argv[2] ?? 'recheck'
const file = process.argv[3] ?? 'challenge.json'
const build = JSON.parse(readFileSync(new URL('./build.json', import.meta.url)))
const items = JSON.parse(readFileSync(new URL('./' + file, import.meta.url)))
function scalar(x) {
  if (typeof x === 'number') return x
  return ({nan:NaN, '+inf':Infinity, '-inf':-Infinity})[x.$float]
}
const samples = items.map(({values, repeat = 1}) => {
  const xs = new Float64Array(values.length * repeat)
  for (let i = 0; i < xs.length; i++) xs[i] = scalar(values[i % values.length])
  return xs
})
const hash = xs => createHash('sha256').update(Buffer.from(xs.buffer, xs.byteOffset, xs.byteLength)).digest('hex')
const fingerprint = xs => {
  if (!(xs instanceof Float64Array) || Object.getPrototypeOf(xs) !== Float64Array.prototype)
    throw TypeError('Expected Float64Array result')
  const normalized = Float64Array.from(xs, x => Number.isNaN(x) ? NaN : x)
  return hash(normalized)
}
if (mode === 'recheck') {
  const report = JSON.parse(readFileSync(new URL('./result.json', import.meta.url)))
  const data = readFileSync(new URL('./challenge.json', import.meta.url))
  if (file !== 'challenge.json' || createHash('sha256').update(data).digest('hex') !== report.challenge_sha256)
    throw Error('Challenge input changed')
  const read = side => {
    const child = spawnSync(process.execPath, [fileURLToPath(import.meta.url), side, file], {encoding:'utf8'})
    if (child.status !== 0) throw Error(child.stderr || 'Child failed')
    return JSON.parse(child.stdout)
  }
  const a = read('original'), b = read('native')
  if (!a.rollback || !b.rollback || b.native_calls !== samples.length ||
      b.abi_calls !== samples.length ||
      JSON.stringify(a.observations) !== JSON.stringify(b.observations) ||
      JSON.stringify(a.observations) !== JSON.stringify(report.executions[0].observations))
    throw Error('Mismatch with independent execution or recorded results')
  console.log(JSON.stringify({status:'compatible', native_calls:b.native_calls, rollback:true}))
} else {
  const module = await import(mode === 'original' ? './' + build.source : './adapter.mjs')
  const fn = module[build.frame]
  if (mode !== 'original') module.enableForComparison()
  const native = mode === 'original' ? null : createRequire(import.meta.url)('./region.node')
  if (native && native.count() !== 0) throw Error('Unexpected startup execution')
  const before = samples.map(hash)
  const observations = samples.map((xs, i) => {
    const out = fn(xs)
    if (native && native.count() !== i+1) throw Error('Incorrect native calls per request')
    if (out.length !== xs.length || out.buffer === xs.buffer || hash(xs) !== before[i])
      throw Error('Mutated, aliased or shortened a buffer')
    return {id: items[i].id, input:before[i], output:fingerprint(out)}
  })
  const native_calls = mode === 'original' ? 0 : module.nativeCalls()
  const abi_calls = native ? native.count() : 0
  const inputs = samples.map(hash)
  let checksum = 0
  const passes = Math.max(1, Math.min(1000, Math.ceil(200000 / samples.reduce((s,x) => s+x.length,0))))
  const pass = () => {
    for (const xs of samples) {
      const out = fn(xs)
      checksum += out.length
      if (out.length && Number.isFinite(out[0])) checksum += out[0] > 0 ? 1 : 0
    }
  }
  for (let i=0; i<5; i++) pass()
  const cpu = cpuUsage(), started = hrtime.bigint()
  for (let i=0; i<passes; i++) pass()
  const elapsed = Number(hrtime.bigint()-started)
  const used = cpuUsage(cpu)
  if (mode !== 'original') module.rollback()
  const rollback = samples.every((x,i) => hash(x)===inputs[i] && fingerprint(fn(x))===observations[i].output)
  if (native && (module.nativeCalls() !== native_calls + (passes+5)*samples.length ||
                 native.count() !== module.nativeCalls())) throw Error('Wrong route count after rollback')
  if (native) {
    module.enableForComparison()
    for (let i=0; i<samples.length; i++) {
      const xs = samples[i], out = fn(xs)
      if (out.buffer === xs.buffer || hash(xs)!==before[i] ||
          fingerprint(out)!==observations[i].output || native.count()!==native_calls+(passes+5)*samples.length+i+1)
        throw Error('Wrong result or execution after reactivation')
    }
    module.rollback()
  }
  console.log(JSON.stringify({observations, rollback, native_calls, abi_calls, passes, checksum,
      elapsed_ns:elapsed, cpu_ns:(used.user+used.system)*1000, rss_bytes:memoryUsage().rss}))
}
