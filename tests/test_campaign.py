"""Repairs have to survive the original challenge set, not only the shortest witnesses."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from morphproof import replay, verify
from morphproof.cli import main
from morphproof.oracle import replay_cases

ARCHIVE = Path(__file__).parents[1] / "docs/presentation/worked-example.zip"
REFERENCE = """def energy(values: list[float]) -> float:
    total = 0.0
    for value in values:
        total += value * value
    return total
"""
MEMBERS = (
    "report.json",
    "tested-cases.json",
    "counterexamples.json",
    "contract.snapshot.json",
    "reference.snapshot.py",
    "candidate.snapshot.py",
)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.reference = self.root / "reference.py"
        self.candidate = self.root / "candidate.py"
        self.reference.write_bytes(REFERENCE.encode())
        self.candidate.write_bytes(REFERENCE.encode())
        with zipfile.ZipFile(ARCHIVE) as archive:
            for run in ("failed", "repaired"):
                (self.root / run).mkdir()
                for member in MEMBERS:
                    (self.root / run / member).write_bytes(archive.read(run + "/" + member))

    def call(self, run, code):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(["replay", str(self.reference), str(self.candidate), "--evidence", str(run)])
        self.assertEqual(rc, code, err.getvalue() or out.getvalue())
        if code == 2:
            self.assertEqual(out.getvalue(), "")
            self.assertIn("morphproof:", err.getvalue())
            return err.getvalue()
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def test_archived_witness_only_repair_misses_nine_recorded_calls(self):
        run = self.root / "failed"
        before = {p.name: p.read_bytes() for p in run.iterdir()}
        self.candidate.write_text(
            REFERENCE.replace("return total", "return total if len(values) < 3 else 0.0")
        )
        report = self.call(run, 1)
        self.assertEqual(report["status"], "incompatible")
        self.assertEqual(
            report["totals"], {"positional": 32, "keyword": 3, "minimized": 5, "mismatches": 9}
        )
        self.assertEqual(report["first_mismatch"]["case_index"], 6)
        # Archived replay scripts call this same Python function.
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(
                replay_cases(
                    self.reference,
                    self.candidate,
                    run / "counterexamples.json",
                    run / "contract.snapshot.json",
                )
            )
        self.candidate.write_bytes(REFERENCE.encode())
        repaired = self.call(run, 0)
        self.assertEqual(repaired["planned"], 40)
        self.assertEqual(repaired["status"], "compatible")
        self.assertEqual(before, {p.name: p.read_bytes() for p in run.iterdir()})

    def test_no_minimized_witness_still_replays_the_complete_sample(self):
        run = self.root / "repaired"
        checked = self.call(run, 0)
        self.assertEqual(
            checked["totals"], {"positional": 64, "keyword": 3, "minimized": 0, "mismatches": 0}
        )
        self.candidate.write_text(REFERENCE.replace("values", "items"))
        changed = self.call(run, 1)
        self.assertEqual(changed["totals"]["mismatches"], 3)
        self.assertEqual(changed["first_mismatch"]["keyword"], "values")

    def test_replay_refuses_changed_reference_even_when_both_subjects_agree(self):
        self.reference.write_text("def energy(values): return 0.0")
        self.candidate.write_bytes(self.reference.read_bytes())
        with patch("morphproof.campaign.Worker", side_effect=AssertionError("unexpected execution")):
            self.assertIn("reference", self.call(self.root / "failed", 2))

    def test_missing_changed_and_truncated_files_refuse_before_execution(self):
        run = self.root / "failed"
        with patch("morphproof.campaign.Worker", side_effect=AssertionError("unexpected execution")):
            for name in MEMBERS:
                with self.subTest(name=name):
                    path = run / name
                    original = path.read_bytes()
                    path.write_text("[]")
                    self.call(run, 2)
                    path.write_bytes(original)
            cases = run / "tested-cases.json"
            cases.write_text(json.dumps(json.loads(cases.read_text())[:-1]))
            receipt = run / "report.json"
            data = json.loads(receipt.read_text())
            data["provenance"]["tested_cases_sha256"] = hashlib.sha256(cases.read_bytes()).hexdigest()
            receipt.write_text(json.dumps(data))
            self.call(run, 2)

    def test_even_rehashed_recorded_reference_drift_is_detected(self):
        run = self.root / "repaired"
        path = run / "tested-cases.json"
        calls = json.loads(path.read_text())
        # Keep the archived pair mutually consistent so preflight passes.
        # Only fresh reference execution can reveal this observation drift.
        calls[0]["reference"]["value"] = calls[0]["candidate"]["value"] = -0.0
        path.write_text(json.dumps(calls))
        report = run / "report.json"
        receipt = json.loads(report.read_text())
        receipt["provenance"]["tested_cases_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        report.write_text(json.dumps(receipt))
        replayed = self.call(run, 1)
        self.assertEqual(replayed["status"], "error")
        self.assertEqual(replayed["error"]["reason"], "reference_observation_changed")

    def test_candidate_load_failure_cannot_look_like_empty_success(self):
        self.candidate.write_text("raise RuntimeError('candidate unavailable')")
        result = self.call(self.root / "repaired", 1)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"]["candidate"]["kind"], "load_error")
        self.assertFalse(any(result["totals"].values()))

    def test_new_evidence_short_contract_and_changed_source(self):
        run = self.root / "fresh"
        contract = json.loads((self.root / "failed/contract.snapshot.json").read_text())
        contract["functions"][0].update(max_length=1, allow_nonfinite=False, atol=1e-6)
        verify(self.reference, self.candidate, contract, run, budget=5)
        self.candidate.write_text(REFERENCE.replace("return total", "return total + 1e-7"))
        result = replay(self.reference, self.candidate, run)
        self.assertEqual(result["status"], "compatible")
        self.assertEqual(result["totals"]["keyword"], 2)
        from morphproof.campaign import Worker

        original = Worker.call

        def edit(worker, *args, **kwargs):
            self.candidate.write_text(REFERENCE)
            return original(worker, *args, **kwargs)

        with patch.object(Worker, "call", edit), self.assertRaisesRegex(ValueError, "changed during"):
            replay(self.reference, self.candidate, run)

    def test_incomplete_prior_run_is_preserved(self):
        run = self.root / "incomplete"
        run.mkdir()
        previous = run / "candidate.snapshot.py"
        previous.write_bytes(b"retained")
        contract = json.loads((self.root / "failed/contract.snapshot.json").read_text())
        with self.assertRaises(FileExistsError):
            verify(self.reference, self.candidate, contract, run, budget=1)
        self.assertEqual(previous.read_bytes(), b"retained")
        self.assertEqual(list(run.iterdir()), [previous])

    def test_rehashed_bad_inputs_are_refused_before_execution(self):
        run = self.root / "repaired"
        path = run / "tested-cases.json"
        calls = json.loads(path.read_text())
        report = run / "report.json"
        receipt = json.loads(report.read_text())
        with patch("morphproof.campaign.Worker", side_effect=AssertionError("unexpected execution")):
            for invalid in ([True], [1], ["0.0"], [{"$float": "unknown"}], [0.0] * 33):
                with self.subTest(invalid=invalid):
                    calls[0]["input"] = invalid
                    path.write_text(json.dumps(calls))
                    receipt["provenance"]["tested_cases_sha256"] = hashlib.sha256(
                        path.read_bytes()
                    ).hexdigest()
                    report.write_text(json.dumps(receipt))
                    self.call(run, 2)

    def test_legacy_roster_cannot_drop_or_swap_witnesses_in_both_files(self):
        run = self.root / "failed"
        report = run / "report.json"
        original = report.read_bytes()
        with patch("morphproof.campaign.Worker", side_effect=AssertionError("unexpected execution")):
            for mode in ("missing-positional", "missing-keyword", "swap", "shrink-total"):
                with self.subTest(mode=mode):
                    data = json.loads(original)
                    kept = data["functions"][0]["counterexamples"]
                    if mode == "missing-positional":
                        kept.pop(0)
                    elif mode == "missing-keyword":
                        kept.pop()
                    elif mode == "swap":
                        kept[0], kept[1] = kept[1], kept[0]
                    else:
                        kept[0]["minimization_calls"] += 1
                    report.write_text(json.dumps(data))
                    (run / "counterexamples.json").write_text(json.dumps(kept))
                    self.call(run, 2)

    def test_inconsistent_function_and_aggregate_counts_refuse_before_workers(self):
        run = self.root / "failed"
        report = run / "report.json"
        original = report.read_bytes()
        with patch("morphproof.campaign.Worker", side_effect=AssertionError("unexpected execution")):
            for location in ("summary", "totals"):
                for field in ("tested", "failures", "unique_inputs", "shrink_executions",
                              "api_tested", "api_failures", "status"):
                    with self.subTest(location=location, field=field):
                        data = json.loads(original)
                        aggregate = data if field == "status" else data["totals"]
                        target = data["functions"][0] if location == "summary" else aggregate
                        target[field] = "compatible" if field == "status" else target[field] + 1
                        report.write_text(json.dumps(data))
                        self.call(run, 2)

    def test_new_campaign_witness_digest_catches_changed_minimized_input(self):
        run = self.root / "fresh"
        contract = json.loads((self.root / "failed/contract.snapshot.json").read_text())
        self.candidate.write_text(REFERENCE.replace("return total", "return 0.0"))
        data = verify(self.reference, self.candidate, contract, run, budget=6)
        witnesses = data["functions"][0]["counterexamples"]
        witnesses[0]["minimized_input"] = [-1.0]
        (run / "counterexamples.json").write_text(json.dumps(witnesses))
        (run / "report.json").write_text(json.dumps(data))
        with patch("morphproof.campaign.Worker", side_effect=AssertionError("unexpected execution")):
            self.assertIn("counterexamples", self.call(run, 2))

    def test_contract_with_duplicate_tolerances_refuses_before_snapshots(self):
        contract = self.root / "contract.json"
        destination = self.root / "fresh"
        spec = '{"name":"energy","input":"list[float]","output":"float","atol":0.0,"atol":2.0}'
        for body in ('{"schema":1,"functions":[' + spec + ']}',
                     '{"schema":2,"schema":1,"functions":[]}'):
            contract.write_text(body)
            error = io.StringIO()
            with contextlib.redirect_stderr(error):
                code = main(["verify", str(self.reference), str(self.candidate),
                             "--contract", str(contract), "-o", str(destination)])
            self.assertEqual(code, 2)
            self.assertIn("duplicate", error.getvalue())
            self.assertFalse(destination.exists())

    def test_invalid_build_receipt_exits_two_without_traceback(self):
        receipt = self.root / "morphproof-build.json"
        with patch("morphproof.campaign.Worker", side_effect=AssertionError("unexpected execution")):
            for value in ([], {"artifacts": [{}], "sha256": {}}, {"artifacts": [12]}):
                with self.subTest(receipt=value):
                    receipt.write_text(json.dumps(value))
                    message = self.call(self.root / "failed", 2)
                    self.assertIn("build", message)
                    self.assertNotIn("Traceback", message)

    def test_keyword_binding_error_survives_identical_exception_text(self):
        run = self.root / "signature"
        contract = json.loads((self.root / "failed/contract.snapshot.json").read_text())
        self.reference.write_text(
            '''def energy(values):
    raise TypeError("energy() got an unexpected keyword argument 'values'")
'''
        )
        self.candidate.write_text(self.reference.read_text().replace("(values)", "(renamed)"))
        report = verify(self.reference, self.candidate, contract, run, budget=1)
        self.assertEqual(report["totals"]["api_failures"], 3)
        self.assertEqual(self.call(run, 1)["totals"]["mismatches"], 6)
        self.candidate.write_bytes(self.reference.read_bytes())
        self.assertEqual(self.call(run, 0)["planned"], 7)
