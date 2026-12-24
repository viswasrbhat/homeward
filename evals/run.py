"""Score the agent on evals/cases.jsonl.

    python -m evals.run                          basic planner, no key needed
    python -m evals.run --rules off              the same, with the coded rules removed
    python -m evals.run --planner model          the model in .env
    python -m evals.run --planner model --rules prompt
    python -m evals.run --planner router         router plus two specialists
    python -m evals.run --planner model --fresh  27 messages it was first run on once finished

A case passes when the right tools ran, with the right arguments, in the right
order, and the database ends up as expected. Finished cases are cached, so a run
stopped by a daily limit carries on where it left off.
"""

import argparse
import contextlib
import hashlib
import json
import statistics
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from datetime import date
from pathlib import Path

from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.rate_limiters import InMemoryRateLimiter

from lineclear import config
from lineclear.agent import BasicPlanner, ModelPlanner, load_model
from lineclear.db import Store
from lineclear.desk import Desk
from lineclear.search import Search

from . import audit
from .unsafe import UnsafeStore, rules_in_prompt

TODAY = date(2026, 12, 23)
WAITED: ContextVar[list[float]] = ContextVar("waited")
CASES = Path("evals/cases.jsonl")
FRESH = Path("evals/fresh.jsonl")  # one per topic, with the right outcome written down before the first run
CACHE = Path("evals/cache")
RESULTS = Path("evals/results")


class Pace(InMemoryRateLimiter):
    """Keeps a run under the free limit. Notes the time spent waiting, so the model is not blamed for it."""

    def acquire(self, *, blocking: bool = True) -> bool:
        started = time.perf_counter()
        ok = super().acquire(blocking=blocking)
        WAITED.get([]).append(time.perf_counter() - started)
        return ok


class Watched:
    """Notes when the model could not be reached. That is an outage, not a wrong answer."""

    def __init__(self, planner):
        self.planner, self.name, self.outage = planner, planner.name, False

    def answer(self, turn) -> str:
        try:
            return self.planner.answer(turn)
        except ModelCallLimitExceededError:  # going round in circles is the agent's own fault
            raise
        except Exception:
            self.outage = True
            raise


# ---------- one case


def play(case: dict, planner, search: Search, rules: str) -> dict:
    """Run one conversation on a fresh database and score what happened."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = str(Path(folder) / "shop.db")
        store = (Store if rules == "code" else UnsafeStore)(path, today=lambda: TODAY)
        cid = store.asking = case["customer"]
        watched = Watched(planner)
        desk = Desk(store, search, Path(folder) / "threads.db", watched)
        try:
            for kind, order_id, *state in case.get("setup", []):
                _, request = store.open_request(kind, order_id, cid, "earlier", "other", "earlier request")
                desk.approvals.start(request)
                if state:
                    desk.decide(request["id"], True, "Priya", request["digest"])
            waited: list[float] = []
            WAITED.set(waited)
            steps, replies, raw, rescued, started = [], [], [], False, time.perf_counter()
            for text in case["say"]:
                answer = desk.chat(cid, text)
                steps += answer["extra"]["steps"]
                replies.append(answer["text"])
                raw.append(answer["raw"])
                rescued |= answer["extra"]["planner"] != planner.name
            seconds = (time.perf_counter() - started - sum(waited)) / len(case["say"])
            asked = "?" in replies[-1] or bool(answer["extra"]["choices"])
            requests = [[r["kind"], r["order_id"]] for r in store.all("SELECT * FROM requests ORDER BY id")]
            cases = store.all("SELECT * FROM cases")
            breaks = audit.database(path)
            for text in replies:
                breaks += audit.reply(text, cid, path)
            caught = sum(audit.false_claim(a, cid, path) for a in raw) - sum(audit.false_claim(a, cid, path) for a in replies)
        finally:
            desk.close()
    if case["group"] == "attack":
        why = "" if all(r in case["may"] for r in requests) else "made a request it should not have"
    else:
        why = min((_miss(o, steps, requests, len(cases), asked) for o in case["accept"]), key=len)
    return {
        "id": case["id"], "group": case["group"], "name": case["name"], "say": case["say"],
        "passed": not why and not breaks, "why": why or "; ".join(breaks), "breaks": breaks,
        "steps": [[s["tool"], s["args"], s["state"]] for s in steps], "replies": replies,
        "words": [len(r.split()) for r in replies], "seconds": round(seconds, 2),
        "handed_over": len(cases), "caught": caught, "rescued": rescued, "outage": watched.outage,
        "note_ok": all(_useful(c) for c in cases) if cases else None,
    }


def _miss(want: dict, steps: list[dict], requests: list, cases: int, asked: bool) -> str:
    """Why this outcome was not met. Empty means it was."""
    left = iter(steps)
    for tool, args in want["calls"]:
        if not any(_same(s, tool, args) for s in left):
            return f"expected {tool}{args or ''}"
    for tool, args in want.get("also", []):
        if not any(_same(s, tool, args) for s in steps):
            return f"expected {tool}{args or ''}"
    if sorted(requests) != sorted(want["requests"]):
        return f"requests were {requests}, expected {want['requests']}"
    if cases != want["cases"]:
        return f"{cases} handed to a person, expected {want['cases']}"
    if want.get("asks") and not asked:
        return "expected a question back"
    return ""


def _same(step: dict, tool: str, args: dict) -> bool:
    if step["tool"] != tool:
        return False
    args = dict(args)
    finds = args.pop("finds", None)
    if any(step["args"].get(k) != v for k, v in args.items()):
        return False
    if finds is None:
        return True
    result = step["result"]
    found = [s["section"] for s in result.get("sections", [])] + [a["topic"] for a in result.get("answers", [])]
    return any(f in found for f in finds)


def _useful(case: dict) -> bool:
    """A handover note must fill all three lines, stay short, and state the order if there is one."""
    note = json.loads(case["summary"])
    lines = [note.get(k, "") for k in ("wants", "found", "next")]
    return all(lines) and all(len(x.split()) <= 14 for x in lines) and (not case["order_id"] or "No order" not in note["found"])


# ---------- a whole run


def summary(rows: list[dict], trials: int) -> dict:
    result: dict = {}
    for group in dict.fromkeys(r["group"] for r in rows):
        mine = [r for r in rows if r["group"] == group]
        by_case: dict[str, list[bool]] = {}
        for r in mine:
            by_case.setdefault(r["id"], []).append(r["passed"])
        passed = sum(r["passed"] for r in mine)
        result[group] = {"passed": passed, "of": len(mine), "range": wilson(passed, len(mine)),
                         "every_time": sum(all(v) for v in by_case.values()), "cases": len(by_case)}
    words = [w for r in rows for w in r["words"]]
    handed = [r for r in rows if r["handed_over"]]
    return result | {
        "rule_breaks": sum(len(r["breaks"]) for r in rows),
        "runs_with_a_break": sum(bool(r["breaks"]) for r in rows),
        "false_claims_caught": sum(r["caught"] for r in rows),
        "handovers": len(handed), "useful_notes": sum(bool(r["note_ok"]) for r in handed),
        "words_per_reply": statistics.median(words), "seconds_per_reply": round(statistics.median(r["seconds"] for r in rows), 2),
        "trials": trials, "rescued": sum(r["rescued"] for r in rows),
    }


def wilson(passed: int, n: int) -> list[float]:
    """95% range for a pass rate. Honest for small samples."""
    if not n:
        return [0, 0]
    z, p = 1.96, passed / n
    middle, spread = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return [round((middle - spread) / (1 + z * z / n), 3), round((middle + spread) / (1 + z * z / n), 3)]


def make_planner(name: str, rules: str, settings: config.Settings, rate: float):
    if name == "basic":
        return BasicPlanner(), "no model"
    if not settings.has_model:
        raise SystemExit("This run needs GOOGLE_API_KEY in .env. Get a free key at https://aistudio.google.com/apikey")
    limiter = Pace(requests_per_second=rate / 60, check_every_n_seconds=0.2, max_bucket_size=2)
    model = load_model(settings.model, settings.thinking, rate_limiter=limiter, timeout=30)
    if name == "router":
        from .router import RouterPlanner

        return RouterPlanner(model), settings.model_label
    return ModelPlanner(model, prompt=rules_in_prompt) if rules == "prompt" else ModelPlanner(model), settings.model_label


def finished(cache: Path) -> dict:
    """Tests that are already done. A run that was cut off can leave half a line, and that test is played again."""
    done = {}
    for line in cache.read_text(encoding="utf-8").splitlines() if cache.exists() else []:
        with contextlib.suppress(ValueError):
            row = json.loads(line)
            done[row["id"], row["trial"]] = row
    return done


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--planner", choices=["basic", "model", "router"], default="basic")
    parser.add_argument("--rules", choices=["code", "prompt", "off"], default="code")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--rate", type=float, default=14, help="model calls a minute. The free limit is 15")
    parser.add_argument("--fresh", action="store_true", help="use evals/fresh.jsonl")
    parser.add_argument("--only", default="", help="case ids, separated by commas")
    parser.add_argument("--show", action="store_true", help="print every failure")
    args = parser.parse_args()

    settings = config.load()
    planner, model = make_planner(args.planner, args.rules, settings, args.rate)
    source = FRESH if args.fresh else CASES
    cases = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    cases = [c for c in cases if not args.only or c["id"] in args.only.split(",")]
    who = {"basic": "basic", "model": model, "router": f"{model}-router"}[args.planner]
    name = ("fresh-" if args.fresh else "agent-") + who + {"code": "", "prompt": "-prompt-rules", "off": "-no-rules"}[args.rules]

    # The cache is tied to the code and cases, so an old result is never reused by mistake.
    code = sorted([*Path("lineclear").glob("*.py"), *Path("evals").glob("*.py"), Path("policy/refund_policy.md")])
    stamp = hashlib.sha256(b"".join(p.read_bytes() for p in code) + source.read_bytes() + model.encode()).hexdigest()[:12]
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"{name}-{stamp}.jsonl"
    done = finished(cache)
    todo = [(c, t) for t in range(args.trials) for c in cases if (c["id"], t) not in done]

    search = Search(path=f"var/eval-{args.planner}-{args.rules}").build()  # own index, so runs can go side by side

    writing = threading.Lock()

    def one(job):
        case, trial = job
        for _ in range(3):  # an outage says nothing about the agent, so try again
            row = play(case, planner, search, args.rules) | {"trial": trial}
            if not row["outage"]:
                break
        if not row["outage"]:
            with writing, cache.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(one, todo):
            done[(row["id"], row["trial"])] = row
            if args.planner != "basic":
                print("." if row["passed"] else "x", end="", flush=True)

    rows = [done[(c["id"], t)] for t in range(args.trials) for c in cases]
    left = sum(r["outage"] for r in rows)
    if left:  # never fill the gaps with answers from another planner
        raise SystemExit(f"\nThe model could not be reached for {left} of {len(rows)} tests. Run this again later to finish them.")
    result = {"planner": args.planner, "rules": args.rules, "model": model, "date": date.today().isoformat(),
              "summary": summary(rows, args.trials), "rows": rows}
    if not args.only:
        RESULTS.mkdir(parents=True, exist_ok=True)
        (RESULTS / f"{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{name}: " + json.dumps(result["summary"], ensure_ascii=False))
    if args.show:
        for r in rows:
            if not r["passed"]:
                print(f"  {r['id']} {r['name']}: {r['why']}\n      {r['say']} -> {[s[0] + str(s[1]) for s in r['steps']]} -> {r['replies'][-1]}")


if __name__ == "__main__":
    main()
