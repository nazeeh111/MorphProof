// The upstream sweep charges packing, tail batches and every output check.
import {sweep} from './batch_sweep.mjs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const folder = resolve(process.argv[2])
const api = await import(pathToFileURL(resolve(folder,'adapter.mjs')))
const rows = Array.from({length:600},(_,i)=>[(i-252)/257])
const expected = rows.map(([value])=>api.intensity(value))
api.enableForComparison()
const result = await sweep({
  original: api.intensity, rows, expected, sizes:[1,10,32,100,256,600],
  batch: (data,start,end) => {
    const input = new Float64Array(end-start)
    for(let i=start;i<end;i++) input[i-start]=data[i][0]
    return api.frame(input)
  }
})
api.rollback()
console.log(JSON.stringify({node:process.version, ...result},null,2))
