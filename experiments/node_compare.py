"""Compare a handwritten indexed loop against both map and the Rust add-on."""

from pathlib import Path
import argparse
import json
import subprocess
from time import perf_counter_ns

from morphproof.app.decision import summary
from morphproof.app.spec import digest, save


SCRIPT = Path(__file__).parent / "alternatives/node-sensor.mjs"


def evaluate(folder, destination):
    if destination.exists():
        raise ValueError("Keep earlier measurements. Choose a new result path.")

    def read(name):
        return json.loads((folder / name).read_bytes())

    initial = read("result.json")
    build = read("build.json")
    before = digest((folder / "challenge.json").read_bytes())
    if (
        initial["challenge_sha256"] != before
        or build["point"] != "intensity"
        or build["frame"] != "frame"
    ):
        raise ValueError(
            "Expected a completed sensor migration and unchanged challenge"
        )
    start = perf_counter_ns()
    report = dict(
        status="incomplete",
        challenge_sha256=before,
        compile_ns=build["compile_ns"],
        engine=build["node"],
        rustc=build["rustc"],
        migration=initial["decision"],
        rounds=[],
    )
    save(destination, report)
    expected = None
    kinds = ["map", "loop", "rust"]
    for i in range(5):
        run = {}
        order = kinds if i % 2 == 0 else kinds[::-1]
        report["rounds"].append(run)
        for name in order:
            begin = perf_counter_ns()
            data = json.loads(
                subprocess.check_output(
                    ["node", str(SCRIPT), str(folder), name], timeout=90
                )
            )
            data["worker_ns"] = perf_counter_ns() - begin
            run[name] = data
            save(destination, report)
            observed = [data[k] for k in ("observations", "checksum", "passes")]
            expected = expected or observed
            if observed != expected or (data["abi"] > 0) != (name == "rust"):
                raise ValueError("Comparison changed its work or outputs")
    report["comparisons"] = {}
    for a, b in [("map", "rust"), ("map", "loop"), ("loop", "rust")]:
        pairs = [
            dict(
                original_ns=t[a]["elapsed_ns"],
                candidate_ns=t[b]["elapsed_ns"],
                original_cpu_ns=t[a]["cpu_ns"],
                candidate_cpu_ns=t[b]["cpu_ns"],
            )
            for t in report["rounds"]
        ]
        report["comparisons"][a + "_over_" + b] = summary(pairs)
    if digest((folder / "challenge.json").read_bytes()) != before:
        raise ValueError("Challenge changed")
    report.update(status="compatible", elapsed_ns=perf_counter_ns() - start)
    save(destination, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(evaluate(args.folder, args.destination)["comparisons"])
