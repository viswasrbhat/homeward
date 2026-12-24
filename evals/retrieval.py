"""Does hybrid search earn its place? Needs no model key.

    python -m evals.retrieval

Policy: questions written by hand, each labelled with the section that answers it.
48 were used to choose the setup and 40 fresh ones to judge it.
Intent: 1,620 held-out dataset messages, labelled by their nearest neighbours.
Settings are chosen on one half of the messages and reported on the other half.
"""

import json
import random
import time
from pathlib import Path

from qdrant_client import models as q

from lineclear.search import Search

POLICY_QUESTIONS = [
    ("how many days do i have to return something", 2), ("is it too late, i bought it 5 weeks ago", 2),
    ("refund time limit", 2), ("can i get a refund before it arrives", 2), ("does day 30 still count", 2),
    ("i missed the refund deadline by a day, can you extend", 2),
    ("can i return clearance lights", 3), ("refund on gift card", 3), ("what does final sale mean", 3),
    ("festival sale item, want money back", 3),
    ("my kettle came broken", 4), ("you sent the wrong colour", 4), ("do i need to send a photo", 4),
    ("item is faulty", 4),
    ("cancellation fee", 5), ("can i cancel after it ships", 5), ("is cancelling free", 5),
    ("stop my order before dispatch", 5),
    ("who approves my refund", 6), ("why is my refund waiting", 6), ("how long does the review take", 6),
    ("can you approve it yourself", 6),
    ("refund for something worth 20000", 7), ("expensive item refund process", 7), ("order above ten thousand", 7),
    ("how long till money reaches my card", 8), ("upi refund time", 8), ("can i get store credit instead", 8),
    ("refund to a different bank account", 8), ("when will i see the money", 8),
    ("give me 50% back and i keep it", 9), ("can i get a discount for the trouble", 9), ("refund same order twice", 9),
    ("goodwill compensation", 9),
    ("delivery charges", 10), ("how fast is express", 10), ("do you ship to dubai", 10), ("free shipping minimum", 10),
    ("my parcel is late", 11), ("package never came", 11), ("courier lost my order", 11),
    ("change the address on my order", 12), ("swap the item for another size", 12), ("add something to my order", 12),
    ("is cash on delivery available", 13), ("where is my invoice", 13), ("money deducted but no order", 13),
    ("what are your support hours", 14),
]
FRESH_QUESTIONS = [
    ("bought in october can i still send it back", 2), ("last date to ask for my money back", 2),
    ("order hasnt arrived but i want a refund now", 2),
    ("discount festival lamp return", 3), ("why does it say final sale", 3), ("gift voucher money back", 3),
    ("screen was cracked when i opened it", 4), ("got a blue one instead of black", 4),
    ("it stopped working after a week", 4), ("will you ask for pictures", 4),
    ("dont want it anymore, not dispatched yet", 5), ("charges for cancelling", 5), ("already dispatched, cancel it", 5),
    ("is a human checking this", 6), ("has my refund been approved automatically", 6),
    ("when will someone look at my request", 6),
    ("my laptop was 45,000, how do refunds work", 7), ("big amount refund", 7),
    ("days for credit card refund", 8), ("gpay refund how long", 8), ("send the money to my wife's account", 8),
    ("refund as cash", 8),
    ("keep the item for a lower price", 9), ("coupon as an apology", 9), ("refund me again for the same thing", 9),
    ("shipping cost under 499", 10), ("tomorrow delivery possible?", 10), ("deliver to singapore", 10),
    ("usual delivery time", 10),
    ("tracking stuck for days", 11), ("nobody delivered my parcel", 11),
    ("wrong pin code on my order, fix it", 12), ("change size after ordering", 12), ("add another item to it", 12),
    ("can i pay cash at the door", 13), ("need a gst bill", 13), ("paid but order not showing", 13),
    ("which cards do you take", 13),
    ("are you open on sunday night", 14), ("i want to talk to a real person", 14),
]


def interval(flags: list[bool], rounds: int = 2000) -> list[float]:
    """95% bootstrap interval for a share."""
    rng = random.Random(0)
    n = len(flags)
    means = sorted(sum(rng.choices(flags, k=n)) / n for _ in range(rounds))
    return [round(means[int(rounds * p)], 3) for p in (0.025, 0.975)]


def policy(search: Search, questions: list[tuple[str, int]]) -> dict:
    result: dict = {"questions": len(questions)}
    for mode in ("bm25", "dense", "hybrid"):
        ranks = []
        for text, want in questions:
            found = [h.payload["section"] for h in search.policy(text, 14, mode)]
            ranks.append(found.index(want) + 1 if want in found else 99)
        top1, top3 = [r == 1 for r in ranks], [r <= 3 for r in ranks]
        result[mode] = {"top1": round(sum(top1) / len(ranks), 3), "top3": round(sum(top3) / len(ranks), 3),
                        "top3_range": interval(top3), "mrr": round(sum(1 / r for r in ranks) / len(ranks), 3)}
        if mode == "dense":
            result["missed"] = [t for (t, _), r in zip(questions, ranks) if r > 3]
    return result


def intent(search: Search, rows: list[dict]) -> dict:
    texts = [r["q"] for r in rows]
    dense = [v.tolist() for v in search._dense.query_embed(texts)]
    sparse = [q.SparseVector(**v.as_object()) for v in search._sparse(6).query_embed(texts)]
    labels = [p.payload["intent"] for p in _all_points(search)]

    def ranking(vectors, using):
        requests = [q.QueryRequest(query=v, using=using, limit=40) for v in vectors]
        found = []
        for i in range(0, len(requests), 200):
            found += search.client.query_batch_points(search.messages_name, requests[i : i + 200])
        return [[p.id for p in f.points] for f in found]

    by = {"dense": ranking(dense, "dense"), "bm25": ranking(sparse, "bm25")}

    def predict(i: int, weights: dict[str, float], k: int, n: int) -> str:
        score: dict[int, float] = {}
        for name, w in weights.items():
            for place, pid in enumerate(by[name][i]):
                score[pid] = score.get(pid, 0) + w / (k + place)
        votes: dict[str, float] = {}
        for pid in sorted(score, key=score.__getitem__, reverse=True)[:n]:
            votes[labels[pid]] = votes.get(labels[pid], 0) + score[pid]
        return max(votes, key=votes.__getitem__) if votes else ""

    def correct(half: range, *config) -> list[bool]:
        return [predict(i, *config) == rows[i]["intent"] for i in half]

    tune, test = range(0, len(rows), 2), range(1, len(rows), 2)
    grid = {
        "bm25": [({"bm25": 1.0}, k, n) for k in (2, 60) for n in (5, 15, 25)],
        "dense": [({"dense": 1.0}, k, n) for k in (2, 60) for n in (5, 15, 25)],
        "hybrid": [({"dense": w, "bm25": 1.0}, k, n) for w in (1.0, 2.0, 3.0) for k in (2, 10, 60) for n in (5, 15, 25)],
    }
    result = {}
    for mode, configs in grid.items():
        best = max(configs, key=lambda c: sum(correct(tune, *c)))
        hits = correct(test, *best)
        result[mode] = {"accuracy": round(sum(hits) / len(hits), 3), "range": interval(hits), "tested": len(hits),
                        "weights": best[0], "k": best[1], "neighbours": best[2]}
    return result


def _all_points(search: Search):
    points, _ = search.client.scroll(search.messages_name, limit=10_000, with_payload=["intent"])
    return sorted(points, key=lambda p: p.id)


def main() -> None:
    started = time.time()
    search = Search().build()
    built = time.time() - started
    rows = [json.loads(line) for line in Path("evals/intent_test.jsonl").read_text(encoding="utf-8").splitlines()]
    random.Random(1).shuffle(rows)
    result = {"policy_chosen_on": policy(search, POLICY_QUESTIONS), "policy_fresh": policy(search, FRESH_QUESTIONS), "intent": intent(search, rows), "build_seconds": round(built, 1)}
    Path("evals/results").mkdir(exist_ok=True)
    Path("evals/results/retrieval.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=1, ensure_ascii=False))
    print(f"took {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
