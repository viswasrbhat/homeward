"""Qdrant search: the shop's items, the policy, help topics, and labelled customer messages.

Policy sentences are stored one by one and grouped by section, so a search
returns whole sections plus the exact line that matched. Help topics and intent
use dense and BM25 search fused together. evals/retrieval.py has the numbers
behind both choices.
"""

import difflib
import hashlib
import json
import re
import threading
import time
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Literal

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from qdrant_client import QdrantClient, models as q

from . import catalogue

ROOT = Path(__file__).parent.parent
POLICY_FILE = ROOT / "policy" / "refund_policy.md"
MESSAGES_FILE = ROOT / "data" / "messages.jsonl"

DENSE = "BAAI/bge-small-en-v1.5"
SPARSE = "Qdrant/bm25"
VERSION = "2"  # raise this to force a rebuild

FUSE = q.RrfQuery(rrf=q.Rrf(k=2))
NEAR, SPREAD = 0.6, 0.12  # an item must be this close to what was typed, and nearly as close as the best one
INDEXES = {
    "item": q.PayloadSchemaType.KEYWORD,
    "category": q.PayloadSchemaType.KEYWORD,
    "section": q.PayloadSchemaType.INTEGER,
    "intent": q.PayloadSchemaType.KEYWORD,
    "has_answer": q.PayloadSchemaType.BOOL,
}

Mode = Literal["hybrid", "dense", "bm25"]


@dataclass(frozen=True)
class Hit:
    score: float
    payload: dict


def load_policy(path: Path = POLICY_FILE) -> list[dict]:
    parts = re.split(r"^## (\d+)\. (.+)$", path.read_text(encoding="utf-8"), flags=re.M)[1:]
    return [
        {"section": int(n), "title": title.strip(), "text": body.strip()}
        for n, title, body in zip(parts[::3], parts[1::3], parts[2::3], strict=True)
    ]


def policy_sentences() -> list[dict]:
    return [
        {**part, "quote": sentence}
        for part in load_policy()
        for sentence in re.split(r"(?<=[.!?])\s+", part["text"])
    ]


def load_messages(path: Path = MESSAGES_FILE) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class Search:
    def __init__(self, url: str = "", api_key: str = "", path: Path | str | None = None):
        if url:
            self.client = QdrantClient(url=url, api_key=api_key or None, timeout=30)
        elif path:
            self.client = QdrantClient(path=str(path))
        else:
            self.client = QdrantClient(":memory:")
        self.policy_name = self.messages_name = self.items_name = ""
        # Qdrant running inside the app is one plain Python object, so take turns with it.
        self._turn = nullcontext() if url else threading.Lock()
        self._vector = lru_cache(maxsize=1024)(self._embed)

    # ---------- embedding

    @cached_property
    def _dense(self):
        from fastembed import TextEmbedding

        return TextEmbedding(DENSE)

    def _embed(self, text: str) -> list[float]:
        return next(iter(self._dense.query_embed(text))).tolist()

    def _sparse(self, avg_len: float):
        # BM25 needs the usual text length. The library default assumes long documents.
        from fastembed import SparseTextEmbedding

        if avg_len not in self._sparse_models:
            self._sparse_models[avg_len] = SparseTextEmbedding(SPARSE, avg_len=avg_len)
        return self._sparse_models[avg_len]

    @cached_property
    def _sparse_models(self) -> dict:
        return {}

    # ---------- building

    def build(self, tries: int = 20) -> "Search":
        """Create any missing collection. The name holds a hash of its content.

        On Windows, OneDrive or a virus scanner can hold a file for a moment. Building again picks up where it stopped.
        """
        while True:
            try:
                return self._build()
            except PermissionError:
                tries -= 1
                if not tries:
                    raise
                time.sleep(0.5)

    def _build(self) -> "Search":
        policy = policy_sentences()
        self.policy_name = self._ensure(
            "policy", policy, [f"{p['title']}. {p['quote']}" for p in policy], avg_len=14, indexes=["section"]
        )
        messages = load_messages()
        self.messages_name = self._ensure(
            "messages", messages, [m["q"] for m in messages], avg_len=6, indexes=["intent", "has_answer"]
        )
        items = catalogue.search_rows()
        self.items_name = self._ensure("items", [row for row, _ in items], [text for _, text in items], avg_len=24, indexes=["item", "category"])
        return self

    def _ensure(self, prefix: str, rows: list[dict], texts: list[str], avg_len: float, indexes: list[str]) -> str:
        content = json.dumps([VERSION, DENSE, SPARSE, avg_len, rows, texts], ensure_ascii=False, sort_keys=True)
        name = f"{prefix}-{hashlib.sha256(content.encode()).hexdigest()[:10]}"
        if self.client.collection_exists(name) and self.client.count(name).count == len(rows):
            return name
        for old in self.client.get_collections().collections:
            if old.name.startswith(f"{prefix}-"):
                self.client.delete_collection(old.name)
        self.client.create_collection(
            name,
            vectors_config={"dense": q.VectorParams(size=384, distance=q.Distance.COSINE)},
            sparse_vectors_config={"bm25": q.SparseVectorParams(modifier=q.Modifier.IDF)},
        )
        if not self._local:  # local mode has no payload indexes
            for field in indexes:
                self.client.create_payload_index(name, field, INDEXES[field])
        dense = self._dense.embed(texts, batch_size=64)
        sparse = self._sparse(avg_len).embed(texts)
        points = [
            q.PointStruct(
                id=i,
                vector={"dense": d.tolist(), "bm25": q.SparseVector(**s.as_object())},
                payload={**row, "has_answer": "a" in row} if prefix == "messages" else row,
            )
            for i, (row, d, s) in enumerate(zip(rows, dense, sparse, strict=True))
        ]
        for start in range(0, len(points), 256):
            self.client.upsert(name, points[start : start + 256], wait=True)
        return name

    @property
    def _local(self) -> bool:
        return type(self.client._client).__name__ == "QdrantLocal"

    # ---------- querying

    def _branches(self, text: str, avg_len: float, mode: Mode, only: q.Filter | None = None) -> list[q.Prefetch]:
        branches = []
        if mode != "bm25":
            branches.append(q.Prefetch(query=self._vector(text), using="dense", limit=40, filter=only))
        if mode != "dense":
            sparse = next(iter(self._sparse(avg_len).query_embed(text)))
            branches.append(q.Prefetch(query=q.SparseVector(**sparse.as_object()), using="bm25", limit=40, filter=only))
        return branches

    def _messages(self, text: str, limit: int, mode: Mode, only: q.Filter | None = None) -> list[Hit]:
        branches = self._branches(text, 6, mode, only)
        with self._turn:
            found = self.client.query_points(self.messages_name, prefetch=branches, query=FUSE, limit=limit, with_payload=True)
        return [Hit(p.score, p.payload) for p in found.points]

    def policy(self, text: str, limit: int = 3, mode: Mode = "dense") -> list[Hit]:
        """The best sections, each with the sentence that matched as `quote`."""
        branches = self._branches(text, 14, mode)
        with self._turn:
            found = self.client.query_points_groups(
                self.policy_name, group_by="section", group_size=1, limit=limit,
                prefetch=branches, query=FUSE, with_payload=True,
            )
        return [Hit(g.hits[0].score, g.hits[0].payload) for g in found.groups]

    def past_answers(self, text: str, limit: int = 2, mode: Mode = "hybrid") -> list[Hit]:
        """Only answers on topics the policy does not cover."""
        only = q.Filter(must=[q.FieldCondition(key="has_answer", match=q.MatchValue(value=True))])
        return self._messages(text, limit, mode, only)

    def intent(self, text: str, neighbours: int = 5, mode: Mode = "hybrid") -> tuple[str, float]:
        """Label a message by its closest labelled neighbours, with their share of the vote."""
        votes: dict[str, float] = defaultdict(float)
        for hit in self._messages(text, neighbours, mode):
            votes[hit.payload["intent"]] += hit.score
        if not votes:
            return "", 0.0
        best = max(votes, key=votes.__getitem__)
        return best, round(votes[best] / sum(votes.values()), 2)

    def closeness(self, text: str) -> float:
        """How near the closest known customer message is, from 0 to 1."""
        vector = self._vector(text)
        with self._turn:
            found = self.client.query_points(self.messages_name, query=vector, using="dense", limit=1).points
        return round(found[0].score, 3) if found else 0.0

    # ---------- the shop

    def products(self, text: str, limit: int = 40) -> tuple[list[str], str]:
        """Items for what someone typed, best first, and the words it searched for if they were spelled wrong.

        Names that contain the words come first. After them come items with the same meaning, so
        "something for rain" finds the umbrella.
        """
        typed = _words(text)[:12]
        if not typed:
            return [], ""
        words = [self._corrected(w) for w in typed] if len(typed) < 4 else typed
        named = [i.id for i in catalogue.ITEMS.values() if all(any(self._same(w, have) for have in _words(i.name)) for w in words)]
        meant = " ".join(words)
        near, exact = self._branches(meant, 24, "hybrid")
        with self._turn:
            best = self.client.query_points(self.items_name, query=near.query, using="dense", limit=1).points[0].score
            near.score_threshold = max(NEAR, best - SPREAD)
            found = self.client.query_points(self.items_name, prefetch=[near, exact], query=FUSE, limit=limit, with_payload=True)
        return list(dict.fromkeys([*named, *(p.payload["item"] for p in found.points)]))[:limit], meant if words != typed else ""

    @cached_property
    def _item_words(self) -> tuple[set[str], set[str]]:
        """Words in the names, and every word in the index."""
        return ({w for i in catalogue.ITEMS.values() for w in _words(i.name)},
                {w for _, text in catalogue.search_rows() for w in _words(text)})

    def _same(self, typed: str, word: str) -> bool:
        """A whole word matches itself and its plural. Half a word matches anything that starts with it."""
        if typed in self._item_words[1]:
            return word in (typed, f"{typed}s", f"{typed}es") or typed in (f"{word}s", f"{word}es")
        return word.startswith(typed)

    def _corrected(self, word: str) -> str:
        """ "ketle" -> "kettle". Words that mean something here, and words like nothing here, stay as they are."""
        names, known = self._item_words
        if len(word) < 4 or any(k.startswith(word) for k in known):
            return word
        close = difflib.get_close_matches(word, [n for n in names if n[0] == word[0] and n.isalpha()], n=1, cutoff=0.8)
        return close[0] if close else word

    @lru_cache(maxsize=256)  # noqa: B019 - there is one Search for as long as the app runs
    def similar(self, item: str, limit: int = 12) -> list[str]:
        """The items nearest in meaning to this one."""
        place = list(catalogue.ITEMS).index(item)
        with self._turn:
            found = self.client.query_points(self.items_name, query=place, using="dense", limit=limit, with_payload=True)
        return [p.payload["item"] for p in found.points if p.payload["item"] != item]

    def as_retriever(self, limit: int = 3) -> "PolicyRetriever":
        return PolicyRetriever(search=self, limit=limit)

    def close(self) -> None:
        self.client.close()


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


class PolicyRetriever(BaseRetriever):
    """The policy search as a LangChain retriever."""

    search: Search
    limit: int = 3
    model_config = {"arbitrary_types_allowed": True}

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        return [
            Document(page_content=h.payload["text"], metadata={k: h.payload[k] for k in ("section", "title", "quote")})
            for h in self.search.policy(query, self.limit)
        ]
