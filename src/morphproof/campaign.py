"""Replay saved calls against explicit, trusted files, without adapting the sample."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from .contracts import unique_object
from .oracle import (
    Worker,
    _artifact_hashes,
    _hash,
    _keep_failure,
    _keyword_inputs,
    _validate,
    equivalent,
)
from .worker import decode


def _canonical(value):
    # JSON comparisons keep -0.0 distinct from 0.0 and booleans distinct from numbers.
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _inputs(record, spec, *, minimized=False):
    raw = record["minimized_input" if minimized else "input"]
    if not isinstance(raw, list) or len(raw) > spec.get("max_length", 256):
        raise ValueError("saved input exceeds the declared list domain")
    for value in raw:
        if type(value) is float and math.isfinite(value):
            continue
        if (
            spec.get("allow_nonfinite", True)
            and isinstance(value, dict)
            and set(value) == {"$float"}
            and value["$float"] in ("nan", "+inf", "-inf")
        ):
            continue
        raise ValueError("invalid float or nonfinite tag in saved input")
    return raw


def _mismatch(spec, row, prefix=""):
    left, right = row[prefix + "reference"], row[prefix + "candidate"]
    for outcome in (left, right):
        if not isinstance(outcome["type"], str) or outcome["kind"] not in ("return", "exception"):
            raise ValueError("invalid saved observation")
        if outcome["kind"] == "exception":
            if not isinstance(outcome["message"], str):
                raise ValueError("invalid saved exception")
        elif outcome["type"] == "float" and type(decode(outcome["value"])) is not float:
            raise ValueError("invalid saved float")
    if left["kind"] == "return" and left["type"] != spec["output"]:
        raise ValueError("recorded reference violates the contract")
    return not equivalent(left, right, spec.get("rtol", 0.0), spec.get("atol", 0.0))


def _check_counts(record, counts, status):
    for key, expected in counts.items():
        if type(record[key]) is not int or record[key] != expected:
            raise ValueError(f"inconsistent campaign count: {key}")
    expected = "incompatible" if counts["failures"] or counts["api_failures"] else "compatible"
    if status != expected:
        raise ValueError("campaign status conflicts with the recorded calls")


def _check_witnesses(spec, rows, summary):
    """Reconstruct expected witness origins from independently recorded calls."""
    origins, signatures, unique = [], set(), set()
    failures = api_failures = keywords = 0
    for row in rows:
        mismatch = _mismatch(spec, row)
        if row["call"] == "positional":
            unique.add(_canonical(row["input"]))
            if mismatch:
                failures += 1
                if _keep_failure(signatures, row["reference"], row["candidate"], row["family"]):
                    origins.append(row)
        else:
            keywords += 1
            if mismatch or row.get("candidate_binding_error") is True:
                api_failures += 1
                origins.append(row)

    witnesses = summary["counterexamples"]
    if not isinstance(witnesses, list) or len(witnesses) != len(origins):
        raise ValueError("missing or extra campaign witnesses")
    shrink = 0
    for row, witness in zip(origins, witnesses):
        count = witness["minimization_calls"]
        if type(count) is not int or not 0 <= count <= 128 - shrink:
            raise ValueError("invalid minimization count")
        shrink += count
        origin = {key: value for key, value in row.items() if key not in ("call", "candidate_binding_error")}
        if row["call"] == "keyword":
            origin["family"] = "keyword-api"
        if any(_canonical(witness[key]) != _canonical(value) for key, value in origin.items()):
            raise ValueError("witness differs from its originating case")
        if ("case_index" in witness) != ("case_index" in row) or witness.get("keyword") != row.get("keyword"):
            raise ValueError("witness has the wrong call mode")
        _inputs(witness, spec, minimized=True)
        if row["call"] == "keyword" and count:
            raise ValueError("keyword witnesses are not minimized")
        if count == 0 and any(
            _canonical(witness["minimized_" + key]) != _canonical(row[key])
            for key in ("input", "reference", "candidate")
        ):
            raise ValueError("unminimized witness differs from the recorded call")
        if count and not _mismatch(spec, witness, "minimized_"):
            raise ValueError("minimized observation does not reproduce a failure")

    counts = {"tested": len(rows) - keywords, "api_tested": keywords,
              "failures": failures, "api_failures": api_failures, "shrink_executions": shrink}
    # Early v1 archives predate the unique-input metric.
    if "unique_inputs" in summary:
        counts["unique_inputs"] = len(unique)
    _check_counts(summary, counts, summary["status"])
    return counts


def _plan(report, contract, cases, witnesses):
    """Check the complete v1 roster before starting either subject."""
    if (
        type(report["schema"]) is not int
        or report["schema"] != 1
        or report["status"] not in ("compatible", "incompatible")
        or report["provenance"]["sources_unchanged"] is not True
    ):
        raise ValueError("a completed v1 campaign with stable sources is required")
    budget = report["provenance"]["budget"]
    _validate(contract, budget, report["provenance"]["seed"])
    if not isinstance(cases, list) or not isinstance(witnesses, list):
        raise TypeError("campaign calls and witnesses must be arrays")
    functions = contract["functions"]
    if len(report["functions"]) != len(functions):
        raise ValueError("campaign function count differs from the contract")
    plan = []
    offset = 0
    reduced = []
    totals = {}
    for spec, summary in zip(functions, report["functions"]):
        name = spec["name"]
        keywords = list(_keyword_inputs(spec))
        if summary["name"] != name or summary["errors"] != []:
            raise ValueError("incomplete campaign function")
        start = offset
        for index in range(budget + len(keywords)):
            row = cases[offset]
            offset += 1
            values = _inputs(row, spec)
            if row["function"] != name:
                raise ValueError("unexpected campaign function order")
            if index < budget:
                if (
                    row["call"] != "positional"
                    or type(row["case_index"]) is not int
                    or row["case_index"] != index
                    or "keyword" in row
                ):
                    raise ValueError("missing or reordered positional case")
            elif (
                row["call"] != "keyword"
                or "case_index" in row
                or type(row.get("candidate_binding_error", False)) is not bool
                or row["keyword"] != spec.get("parameter", "values")
                or _canonical(values) != _canonical(keywords[index - budget])
            ):
                raise ValueError("missing or changed keyword case")
            plan.append((spec, row, row["call"]))
        counts = _check_witnesses(spec, cases[start:offset], summary)
        if ("unique_inputs" in counts) != ("unique_inputs" in report["totals"]):
            raise ValueError("inconsistent unique input accounting")
        for field, count in counts.items():
            totals[field] = totals.get(field, 0) + count
        for witness in summary["counterexamples"]:
            reduced.append(witness)
            plan.append((spec, witness, "minimized"))
    _check_counts(report["totals"], totals, report["status"])
    if offset != len(cases) or _canonical(reduced) != _canonical(witnesses):
        raise ValueError("extra cases or changed counterexamples")
    return plan


def _load(directory, reference):
    identities = {}

    def read(name):
        raw = (directory / name).read_bytes()
        identities[name] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw, object_pairs_hook=unique_object)

    report = read("report.json")
    contract = read("contract.snapshot.json")
    cases = read("tested-cases.json")
    witnesses = read("counterexamples.json")
    provenance = report["provenance"]
    for role in ("reference", "candidate"):
        name = role + ".snapshot.py"
        identities[name] = _hash(directory / name)
        if identities[name] != provenance[role + "_sha256"]:
            raise ValueError(f"{role} snapshot differs from campaign")
    if _hash(reference) != provenance["reference_sha256"]:
        raise ValueError("reference source changed since the recorded campaign")
    if hashlib.sha256(_canonical(contract).encode()).hexdigest() != provenance["contract_sha256"]:
        raise ValueError("saved contract differs from campaign")
    if identities["tested-cases.json"] != provenance["tested_cases_sha256"]:
        raise ValueError("tested calls differ from campaign")
    if "counterexamples_sha256" in provenance and identities["counterexamples.json"] != provenance["counterexamples_sha256"]:
        raise ValueError("counterexamples differ from campaign")
    return _plan(report, contract, cases, witnesses), identities


def replay(reference: Path, candidate: Path, evidence: Path) -> dict:
    """Recheck every recorded and minimized call. Only explicit subject paths execute."""
    reference, candidate, directory = (Path(path).resolve() for path in (reference, candidate, evidence))
    if reference == candidate or not reference.is_file() or not candidate.is_file():
        raise ValueError("supply two distinct trusted module files")
    try:
        plan, hashes = _load(directory, reference)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("invalid or incomplete replay campaign") from exc
    candidate_hash = _hash(candidate)
    artifacts = _artifact_hashes(candidate)
    counts = {"positional": 0, "keyword": 0, "minimized": 0, "mismatches": 0}
    result = {
        "schema": 1,
        "kind": "campaign-replay",
        "status": "compatible",
        "planned": len(plan),
        "totals": counts,
        "evidence_sha256": hashes,
        "candidate_sha256": candidate_hash,
        "artifact_sha256": artifacts,
        "scope": "Recorded calls and minimized witnesses only. Other inputs and dependencies remain unverified.",
    }
    ref, cand = Worker(reference), Worker(candidate)
    try:
        for spec, row, kind in plan:
            name, keyword = spec["name"], row.get("keyword")
            prefix = "minimized_" if kind == "minimized" else ""
            raw = row[prefix + "input"]
            values = decode(raw)
            left = ref.call(name, values, keyword=keyword)
            right = cand.call(name, values, keyword=keyword)
            a, b = left["outcome"], right["outcome"]
            problem = None
            if any(v.get("kind") not in ("return", "exception") for v in (a, b)):
                problem = "worker_error"
            elif left.get("binding_error") or (a["kind"] == "return" and a["type"] != "float"):
                problem = "invalid_reference_contract"
            elif _canonical(a) != _canonical(row.get(prefix + "reference")):
                problem = "reference_observation_changed"
            elif right.get("binding_error") or not equivalent(
                a, b, spec.get("rtol", 0.0), spec.get("atol", 0.0)
            ):
                problem = "mismatch"
            if problem in (None, "mismatch"):
                counts[kind] += 1
            if problem is None:
                continue
            detail = {
                "reason": problem,
                "function": name,
                "call": kind,
                "keyword": keyword,
                "case_index": row.get("case_index"),
                "input": raw,
                "reference": a,
                "candidate": b,
            }
            if problem != "mismatch":
                result.update(status="error", error=detail)
                break
            counts["mismatches"] += 1
            result["status"] = "incompatible"
            result.setdefault("first_mismatch", detail)
    finally:
        ref.close()
        cand.close()
    if (
        _hash(reference) != hashes["reference.snapshot.py"]
        or _hash(candidate) != candidate_hash
        or _artifact_hashes(candidate) != artifacts
        or any(_hash(directory / name) != digest for name, digest in hashes.items())
    ):
        raise ValueError("subject or evidence changed during replay")
    return result
