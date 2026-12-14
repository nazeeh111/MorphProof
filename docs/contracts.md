# The supported contract

Version 0.1 accepts a file with pure deterministic public numerical functions,
each taking one positional or named `list[float]` parameter and returning a float.
The initial compiler accepts float local assignments, ordered loops over the list
or constant slices, constant indexing, `+ - * /`, `abs`, `len`, numeric comparisons,
boolean conditions, `if`, and literal supported exceptions. Unsupported syntax
fails before output generation; there is no fallback to Python.

The independent verifier also compares Python candidates outside the compiler's
syntax subset, provided their observable API fits the declared domain. It compares
return types, binary64 values, signed zero, infinities, NaN class, and exception
type/message. Tolerances default to exact equality and may only be explicitly
changed in the user-reviewed contract. A duplicate JSON key anywhere in a
contract is refused before snapshots are written. NaN payload bits, traceback text, timing,
side effects, object identity and undocumented exports are outside this contract.

```json
{
  "schema": 1,
  "functions": [{
    "name": "energy", "parameter": "values",
    "input": "list[float]", "output": "float",
    "max_length": 256, "rtol": 0.0, "atol": 0.0
  }]
}
```

`max_length` bounds generated input length, not a runtime guard on the resulting
package. Floats include NaN and infinity unless `allow_nonfinite: false` is
explicitly declared. Integers, mixed types, custom sequences, multiple arguments,
stateful functions, imports and dynamic dispatch are not compiler claims. The
Python wrapper preserves the declared parameter name; three keyword-call checks
supplement the main positional test budget. Missing/default/extra arguments and
reflection details are not covered.

`morphproof discover module.py -o contract.json` inventories one-argument public
function signatures and proposes this bounded domain. Review it before use.
Discovery does not infer the actual type contract or prove documentation.

# Evidence accounting

`--budget N` means N differential pairs per function. Each pair invokes one
reference and one candidate. Each function has up to 128 additional minimization
pairs and three named-call checks, reported separately. Test selection uses only
source structure and reference coverage/outcomes; candidate outputs cannot steer
acceptance. Every generated challenge and observed result is saved in
`tested-cases.json`. A 3-second per-response timeout marks infrastructure errors
as `error`, never as a successful compatibility result.

The original and candidate module bytes are captured and hashed. For generated
Rust candidates, `morphproof-build.json` lists the native binary, Rust source and
build metadata; their hashes must remain unchanged throughout verification.
Imported dependencies beyond that declared set are not frozen. Record your lock
files and environment when reviewing a production transformation.

Finite tests give evidence for sampled inputs. No universal proof or symbolic
certificate is produced in this release. CrossHair and formal tools may add
specific properties later; they do not justify claims about untested native code.

## Replay a campaign

The installed command and Python API accept the original reference module,
a current candidate module or rebuilt wrapper, and a complete evidence
directory. Use a new directory for each fresh verification. Nonempty
destinations are refused to protect incomplete runs as well as finished reports.

```python
from morphproof import replay

report = replay("examples/kernels.py", "examples/alternate.py", "examples/demo/failed")
print(report["status"], report["planned"])  # compatible 398
```

### What is checked

1. Keep `report.json`, `tested-cases.json`, `counterexamples.json`,
   `contract.snapshot.json`, `reference.snapshot.py` and
   `candidate.snapshot.py` together. MorphProof checks the v1 source and
   contract identities, tested-case digest, function order, call counts,
   input domain, keyword names and witness records before execution.
   Replay derives the first four distinct positional failure signatures
   per function and every keyword failure from the saved calls. It checks
   the expected witnesses in order, the reported statuses, failure counts
   and shrink totals. New campaigns also hash the counterexample file.
   Older v1 runs without this digest still get the structural checks.
   Campaigns that ended in error are incomplete. Correct the cause and run
   a new verification.
2. The current reference must match the recorded source bytes. The candidate
   may change. Rebuild a generated Rust extension before replay. Each supplied
   trusted module runs in a separate local worker. The recorded reference
   outcome must match the new observation exactly, including signed zero,
   tagged nonfinite results and exception messages. Only the candidate
   comparison applies the declared tolerances.
3. Replay runs the **saved inputs**, including duplicate calls. It counts
   positional and keyword cases separately, then runs the minimized examples
   for each function. Counts include completed comparisons only. A worker
   that fails at startup leaves all comparison counts at zero.
   A compatible campaign with no minimized examples still
   replays all original cases. Intermediate shrink attempts were never saved
   and are excluded. [Delta debugging](https://www.debuggingbook.org/html/DeltaDebugger.html)
   explains why a reduced example is valuable for diagnosis.
   [Hypothesis](https://hypothesis.readthedocs.io/en/latest/tutorial/replaying-failures.html)
   also supports retaining concrete examples for repeatable regression tests.
4. MorphProof checks the current modules, declared build artifacts and
   evidence files again after execution. The returned hashes describe
   those bytes. They cannot authenticate a producer or guarantee that
   dependencies, environment or unrecorded inputs match another run.

### Reading the result

| Exit | Result | Next step |
| --- | --- | --- |
| 0 | `compatible` on the saved calls | Run a fresh campaign to challenge additional inputs. |
| 1 | `incompatible` | Inspect `first_mismatch`, repair, rebuild if needed and replay. |
| 1 | `error` | Inspect `error.reason` for a changed reference observation, invalid reference contract or worker failure. Partial counts cannot establish compatibility. |
| 2 | Invalid or changed inputs | See stderr. Restore the original evidence or create a new campaign for changed inputs. |

The command emits JSON to stdout for completed replay attempts. Mismatches
can include input values and exception text. Keep these reports private when
they contain sensitive data. Existing generated `replay.py` scripts that
call `morphproof.oracle.replay_cases` use the complete sibling campaign
with this installation and retain their boolean exit convention. Historical
bundled engines retain their own behavior.
