// Unit harness for the offline report's event handlers. No browser, server or network.
import assert from "node:assert/strict"
import fs from "node:fs"
import vm from "node:vm"

const {ids, source, data, tabs} = JSON.parse(fs.readFileSync(0, "utf8"))
class Element {
  constructor() {
    this.style = {}
    this.children = []
    this.dataset = {}
    this.value = ""
    this.attrs = {}
    this.text = ""
  }
  set textContent(x) {
    this.text = String(x)
    this.children = []
  }
  get textContent() {
    return this.text + this.children.map(c => c.textContent).join("")
  }
  setAttribute(k,v) { this.attrs[k] = v }
  append(x) { this.children.push(x) }
  replaceChildren(...xs) { this.children = xs }
  click() {
    if (this.download) downloads.push(this.download)
    else this.onclick()
  }
}

const nodes = Object.fromEntries(ids.map(id=>[id,new Element()]))
const downloads = []
nodes.records.textContent = JSON.stringify(data)
nodes.file.value = "port.rs"
nodes.clock.value = "cpu_ns"
for (const name of tabs) {
  const button = new Element()
  button.dataset.view = name
  nodes.tabs.append(button)
}
const document = {
  createElement: () => new Element(),
  getElementById: key => {
    assert.ok(key in nodes, "Unknown element "+key)
    return nodes[key]
  }
}
vm.runInNewContext(source,{document, Blob, URL, setTimeout: f=>f()},{timeout:3000})
assert.equal(nodes.editor.value,data.sources["port.rs"])
for (const button of nodes.tabs.children) {
  button.click()
  for (const view of tabs) assert.equal(nodes[view].hidden,button.dataset.view!==view)
}
nodes.editor.value = "unsaved work"
nodes.editor.oninput()
nodes.file.value = "bindings.py"
nodes.file.onchange()
assert.equal(nodes.editor.value,data.sources["bindings.py"])
nodes.file.value = "port.rs"
nodes.file.onchange()
assert.equal(nodes.editor.value,"unsaved work")
nodes.save.click()
nodes.download.click()
assert.deepEqual(downloads,["port.rs","morphproof-trial.json"])
nodes.filter.value="no matching frame"
nodes.filter.oninput()
assert.match(nodes.edges.textContent,/No matching records/)
nodes.filter.value=""
nodes.filter.oninput()
for (const button of nodes.choices.children) {
  button.click()
  assert.equal(nodes.comparison.hidden,false)
  assert.equal(button.attrs["aria-pressed"],"true")
  const row = JSON.parse(nodes.raw.textContent)
  if (row.summary) {
    assert.equal(nodes.plot.children.length, row.pairs.length)
    for (const clock of ["ns","cpu_ns"]) {
      nodes.clock.value=clock
      nodes.clock.onchange()
      assert.ok(nodes.metric.textContent.includes(row.summary[clock==="ns"?"speedup":"cpu_speedup"].toFixed(2)))
    }
    if (row.retained_requests?.length) assert.ok(nodes.stats.textContent.includes(row.retained_requests[0]))
    if (row.violations?.length) assert.match(nodes.stats.textContent,/Cost limits missed/)
  } else {
    assert.equal(nodes.incomplete.hidden,false)
  }
}
if (data.implementation_changed?.length) assert.match(nodes.verdict.textContent,/Unverified/)
