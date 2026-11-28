"""Regression evaluation (stretch feature): compare a candidate agent with an accepted baseline.

    python -m forgeai regress --baseline <run|iter dir|results.json|config.json>
                              --candidate <same kinds> [--evals <evals.json|run dir>] [--out DIR]

Each side is either
  * existing judged results (a run folder -> its final iteration, an `iter_<n>` folder, or a
    `results.json`): compared without any LLM call, or
  * an agent config JSON: answered and judged now on the eval set with the existing Judge
    (`judge.runner.eval_cases`, reproducible eval decoding).

Results are only compared when both sides used the same eval set (same case ids and questions);
otherwise the report says the sets are incompatible instead of producing misleading numbers.
The accept/reject verdict reuses the optimizer's policy (`optimizer.loop.decide`).
Writes `regression.json` and `regression.md`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from forgeai.schemas.evals import GeneratedEvalSet, Scorecard
from forgeai.schemas.judge import CaseResult


class RegressionError(ValueError):
    """Inputs cannot be compared (missing files, incompatible eval sets)."""


@dataclass
class Side:
    """One side of the comparison: judged results per case (+ agent rows)."""

    label: str
    source: str
    results: dict[str, CaseResult]
    rows: dict[str, dict[str, Any]] = field(default_factory=dict)
    questions: dict[str, str] = field(default_factory=dict)
    evaluated_now: bool = False


# --- loading --------------------------------------------------------------------------------

def _rel(p: Path) -> str:
    from forgeai.paths import portable_path

    return portable_path(p)


def results_file_for(path: Path) -> Path | None:
    """results.json for a run folder (final iteration), an iter folder, or the file itself."""
    path = Path(path)
    if path.is_file() and path.name == "results.json":
        return path
    if (path / "results.json").is_file():
        return path / "results.json"
    its = path / "iterations.json"
    if its.is_file():
        n = json.loads(its.read_text("utf-8")).get("final_iteration", 0) or 0
        if (path / f"iter_{n}" / "results.json").is_file():
            return path / f"iter_{n}" / "results.json"
    if (path / "iter_0" / "results.json").is_file():
        return path / "iter_0" / "results.json"
    return None


def evals_file_for(path: Path) -> Path | None:
    """The evals.json belonging to a run / iteration / results path, if any."""
    path = Path(path)
    for cand in (path, path.parent, path.parent.parent):
        if cand.is_file() and cand.name == "evals.json":
            return cand
        if cand.is_dir() and (cand / "evals.json").is_file():
            return cand / "evals.json"
    return None


def is_config(path: Path) -> bool:
    """True for an AgentConfig JSON file."""
    path = Path(path)
    if not (path.is_file() and path.suffix == ".json" and path.name != "results.json"):
        return False
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and "system_prompt" in data and "retrieval" in data


def load_results(path: Path, label: str) -> Side:
    """Judged results from disk (no LLM)."""
    f = results_file_for(path)
    if f is None:
        raise RegressionError(f"{label}: no judged results found at {path}")
    rows = json.loads(f.read_text("utf-8"))
    res = {r["result"]["case_id"]: CaseResult.model_validate(r["result"]) for r in rows}
    return Side(label=label, source=_rel(f), results=res,
                rows={r["result"]["case_id"]: r.get("agent", {}) for r in rows},
                questions={k: v.question for k, v in res.items()})


def evaluate_config(config: Path, evals: Path, label: str, llm: Any = None) -> Side:
    """Answer and judge every case of `evals` with `config` now (existing Judge)."""
    from forgeai.judge.runner import eval_cases

    evalset = GeneratedEvalSet.model_validate_json(Path(evals).read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    run_dir = Path(evals).parent
    res = eval_cases(run_dir, config, [c.id for c in evalset.cases], llm=llm,
                     evals_path=evals, rows_out=rows)
    return Side(label=label, source=_rel(Path(config)), results=res,
                rows={r["result"]["case_id"]: r.get("agent", {}) for r in rows},
                questions={c.id: c.question for c in evalset.cases}, evaluated_now=True)


def eval_fingerprint(questions: dict[str, str]) -> str:
    """Identity of an eval set: hash of sorted (case id, question)."""
    blob = "\n".join(f"{k}\t{questions[k]}" for k in sorted(questions))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def compatibility(a: Side, b: Side) -> tuple[bool, str]:
    """Same case ids and the same questions -> comparable."""
    ia, ib = set(a.questions), set(b.questions)
    if ia != ib:
        return False, (f"different eval cases ({len(ia - ib)} only in {a.label}, "
                       f"{len(ib - ia)} only in {b.label})")
    diff = [k for k in ia if a.questions[k].strip() != b.questions[k].strip()]
    if diff:
        return False, f"same case ids but {len(diff)} different questions (e.g. {diff[0]})"
    return True, f"same eval set ({len(ia)} cases, fingerprint {eval_fingerprint(a.questions)})"


# --- comparison -----------------------------------------------------------------------------

def _check(r: CaseResult, name: str) -> bool | None:
    c = next((c for c in r.checks if c.name == name), None)
    return None if c is None else c.passed


def _tools(row: dict[str, Any]) -> list[str]:
    return sorted(t.get("tool", "?") for t in row.get("tool_calls", []) if t.get("ok", True))


def _scorecard(results: dict[str, CaseResult]) -> Scorecard:
    vals = list(results.values())
    return Scorecard(iteration=0, total=len(vals), passed=sum(v.passed for v in vals),
                     mean_score=round(sum(v.score for v in vals) / len(vals), 3) if vals else 0.0)


def compare(baseline: Side, candidate: Side, tolerance: float = 0.01) -> dict[str, Any]:
    """Per-case and aggregate comparison plus the accept verdict (optimizer policy)."""
    from forgeai.optimizer.loop import decide

    ok, why = compatibility(baseline, candidate)
    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "baseline": {"label": baseline.label, "source": baseline.source,
                     "evaluated_now": baseline.evaluated_now},
        "candidate": {"label": candidate.label, "source": candidate.source,
                      "evaluated_now": candidate.evaluated_now},
        "compatible": ok, "compatibility": why,
    }
    if not ok:
        report["verdict"] = {"accept": False, "reason": f"not comparable: {why}"}
        return report
    sb, sc = _scorecard(baseline.results), _scorecard(candidate.results)
    cases, fixed, regressed, same_pass, same_fail = [], [], [], [], []
    dims = {k: {"baseline": 0, "candidate": 0} for k in
            ("refusal_correct", "grounded", "sources_ok")}
    tool_changes = []
    for cid in sorted(baseline.results):
        b, c = baseline.results[cid], candidate.results[cid]
        status = ("fixed" if c.passed and not b.passed else
                  "regressed" if b.passed and not c.passed else
                  "unchanged_pass" if c.passed else "unchanged_fail")
        {"fixed": fixed, "regressed": regressed, "unchanged_pass": same_pass,
         "unchanged_fail": same_fail}[status].append(cid)
        for side, r in (("baseline", b), ("candidate", c)):
            dims["refusal_correct"][side] += bool(r.refused_correctly)
            dims["grounded"][side] += r.grounded is not False
            dims["sources_ok"][side] += _check(r, "sources") is not False
        tb, tc = _tools(baseline.rows.get(cid, {})), _tools(candidate.rows.get(cid, {}))
        if tb != tc:
            tool_changes.append({"case": cid, "baseline": tb, "candidate": tc})
        cases.append({"case": cid, "status": status, "baseline_score": b.score,
                      "candidate_score": c.score, "score_delta": round(c.score - b.score, 3),
                      "baseline_flags": b.failure_flags, "candidate_flags": c.failure_flags})
    accept, confirmed, reason = decide(sb, sc, fixed, regressed, [], tolerance)
    reason = ("improvement confirmed by the regression policy" if accept else
              reason.replace("REVERTED: ", "").replace("no confirmed score", "no score"))
    report.update({
        "summary": {
            "cases": sb.total,
            "baseline": {"passed": sb.passed, "pass_rate": round(sb.pass_rate, 4),
                         "mean_score": sb.mean_score},
            "candidate": {"passed": sc.passed, "pass_rate": round(sc.pass_rate, 4),
                          "mean_score": sc.mean_score},
            "pass_rate_delta": round(sc.pass_rate - sb.pass_rate, 4),
            "mean_score_delta": round((sc.mean_score or 0) - (sb.mean_score or 0), 3),
            "fixed": fixed, "regressed": regressed,
            "unchanged_pass": same_pass, "unchanged_fail": same_fail},
        "dimensions": dims,
        "tool_behaviour_changes": tool_changes,
        "cases": cases,
        "verdict": {"accept": accept, "reason": reason,
                    "policy": "accept iff the pass rate rises by more than the tolerance and "
                              "fewer cases regress than are fixed (optimizer policy; no re-check "
                              "of flips here)"},
    })
    return report


def regression_markdown(r: dict[str, Any]) -> str:
    """Readable regression report."""
    L = ["# Regression report", "",
         f"- Baseline: **{r['baseline']['label']}** (`{r['baseline']['source']}`)"
         + (" — evaluated now" if r["baseline"]["evaluated_now"] else ""),
         f"- Candidate: **{r['candidate']['label']}** (`{r['candidate']['source']}`)"
         + (" — evaluated now" if r["candidate"]["evaluated_now"] else ""),
         f"- Eval sets: {r['compatibility']}", ""]
    if not r["compatible"]:
        return "\n".join(L + ["**Not comparable.** The two sides were evaluated on different "
                              "eval sets, so pass rates and per-case changes would mislead.",
                              ""])
    s = r["summary"]
    b, c = s["baseline"], s["candidate"]
    v = r["verdict"]
    L += [f"**Verdict: {'ACCEPT' if v['accept'] else 'REJECT'}** — {v['reason']}", "",
          "| | Baseline | Candidate | Delta |", "|---|---|---|---|",
          f"| Passed | {b['passed']}/{s['cases']} ({b['pass_rate']:.0%}) | {c['passed']}/"
          f"{s['cases']} ({c['pass_rate']:.0%}) | {s['pass_rate_delta']:+.0%} |",
          f"| Mean score | {b['mean_score']} | {c['mean_score']} | {s['mean_score_delta']:+} |"]
    for k, d in r["dimensions"].items():
        L.append(f"| {k.replace('_', ' ')} | {d['baseline']} | {d['candidate']} | "
                 f"{d['candidate'] - d['baseline']:+d} |")
    L += ["", f"- Fixed ({len(s['fixed'])}): {', '.join(s['fixed']) or '-'}",
          f"- Regressed ({len(s['regressed'])}): {', '.join(s['regressed']) or '-'}",
          f"- Unchanged: {len(s['unchanged_pass'])} passing, {len(s['unchanged_fail'])} failing"]
    if r["tool_behaviour_changes"]:
        L += ["", "Tool behaviour changes:"] + [
            f"- {t['case']}: {t['baseline'] or 'none'} -> {t['candidate'] or 'none'}"
            for t in r["tool_behaviour_changes"]]
    changed = [x for x in r["cases"] if x["status"] in ("fixed", "regressed")]
    if changed:
        L += ["", "| Case | Status | Score | Candidate flags |", "|---|---|---|---|"]
        L += [f"| {x['case']} | {x['status']} | {x['baseline_score']:.2f} -> "
              f"{x['candidate_score']:.2f} | {', '.join(x['candidate_flags']) or '-'} |"
              for x in changed]
    return "\n".join(L) + "\n"


def write_regression(out_dir: Path, report: dict[str, Any]) -> dict[str, Path]:
    """Write `regression.json` + `regression.md` into `out_dir`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    j, m = out_dir / "regression.json", out_dir / "regression.md"
    j.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    m.write_text(regression_markdown(report), encoding="utf-8")
    return {"json": j, "md": m}


def load_side(spec: Path, label: str, evals: Path | None, llm: Any = None) -> Side:
    """Results from disk, or a config evaluated now on `evals`."""
    spec = Path(spec)
    if is_config(spec):
        if evals is None:
            raise RegressionError(f"{label} is a config: --evals is required to evaluate it")
        return evaluate_config(spec, evals, label, llm)
    return load_results(spec, label)


def run_regression(baseline: Path, candidate: Path, evals: Path | None = None,
                   out_dir: Path | None = None, llm: Any = None) -> tuple[dict[str, Any],
                                                                         dict[str, Path]]:
    """Load/evaluate both sides, compare, write the reports."""
    ev = Path(evals) if evals else None
    if ev is not None and ev.is_dir():
        ev = ev / "evals.json"
    if ev is None and not (is_config(Path(baseline)) and is_config(Path(candidate))):
        ev = evals_file_for(Path(baseline)) if not is_config(Path(baseline)) else None
    b = load_side(Path(baseline), "baseline", ev, llm)
    c = load_side(Path(candidate), "candidate", ev or evals_file_for(Path(candidate)), llm)
    report = compare(b, c)
    if out_dir is None:  # never write into a (possibly committed) run folder by default
        from forgeai.config import get_settings

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out_dir = Path(get_settings().runs_dir) / "_regressions" / stamp
    return report, write_regression(Path(out_dir), report)
