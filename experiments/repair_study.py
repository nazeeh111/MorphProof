"""A deterministic repair drill. The two intentional faults exist only in this experiment."""

from __future__ import annotations

import argparse
from pathlib import Path
from time import perf_counter_ns

from morphproof.app import migrate
from morphproof.app.spec import save, loads
from morphproof.workbench import render


def drill(root):
    started = perf_counter_ns()
    src = root / "example"
    src.mkdir(parents=True)
    (src / "score.py").write_text("""def energy(values):
    total = 0.0
    for sample in values:
        total += sample * sample
    return total
""")
    manifest = src / "application.json"
    save(
        manifest,
        dict(
            entry="score:energy",
            sources=["score.py"],
            effects="pure",
            schema="morphproof/application@1",
            regions={"score:energy": "reduce"},
        ),
    )
    probes = src / "probe.json"
    save(
        probes,
        [
            dict(id="sample", args=[[4.0, -1.0, 2.0, 9.0]]),
            dict(id="signs", args=[], kwargs=dict(values=[-3.0, 0.0, -1.0])),
            dict(id="empty", args=[[]]),
        ],
    )
    work = root / "study"
    migrate(manifest, probes, work, budget=1, prepare_only=True)
    port = work / "edit" / "port.rs"
    emitted = port.read_text()
    # The first edit must genuinely fail in the Rust compiler.
    port.write_text(emitted + "\nfn type_error() -> f64 { false }\n")
    try:
        migrate(manifest, probes, work, resume=True)
    except RuntimeError:
        diagnostic = loads((work / "attempt-001" / "build.json").read_bytes())
        if "E0308" not in str(diagnostic["diagnostics"]):
            raise
    else:
        raise AssertionError("Type error unexpectedly compiled")
    change = "values.iter().copied()"
    if emitted.count(change) != 1:
        raise AssertionError("Unexpected source shape")
    port.write_text(emitted.replace(change, change + ".skip(1)"))
    broken = migrate(manifest, probes, work, resume=True)
    attempt = broken["generations"][-1]["attempts"][0]
    assert attempt["status"] == "incompatible" and attempt["witness"]["reproduced"]
    case = attempt["witness"]["cases"][-1]
    assert len(case["args"][0]) == 1
    # The omission is observable even for a singleton. Restore exactly that edit.
    port.write_text(port.read_text().replace(change + ".skip(1)", change))
    repaired = migrate(manifest, probes, work, resume=True)
    assert repaired["generations"][-1]["attempts"][0]["status"] == "compatible"
    assert port.read_text() == emitted
    render(work)
    result = dict(
        status="compatible on development only",
        witness=case,
        decision=repaired["decision"],
        builds=len(repaired["generations"]),
        repair="scripted removal of seeded faults",
        elapsed_ns=perf_counter_ns() - started,
    )
    save(root / "result.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    print(drill(parser.parse_args().output))
