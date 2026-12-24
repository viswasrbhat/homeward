import pytest

from lineclear.search import Search, load_messages, load_policy


@pytest.mark.parametrize("question,section", [
    ("how many days do I have to ask for a refund", 2),
    ("how long does a UPI refund take", 8),
    ("can you change my delivery address", 12),
    ("is there a fee for cancelling", 5),
])
def test_policy_search_quotes_the_policy_word_for_word(search, question, section):
    hits = {h.payload["section"]: h.payload for h in search.policy(question)}
    assert section in hits
    whole = {p["section"]: p["text"] for p in load_policy()}
    assert all(p["quote"] in whole[s] and p["text"] == whole[s] for s, p in hits.items())


def test_each_section_appears_once(search):
    sections = [h.payload["section"] for h in search.policy("refund", limit=5)]
    assert len(sections) == len(set(sections)) == 5


def test_past_answers_never_cover_policy_topics(search):
    """Many dataset answers promise things our policy forbids, so they must not come back."""
    allowed = {m["intent"] for m in load_messages() if m.get("a")}
    assert allowed.isdisjoint({"get_refund", "cancel_order", "change_shipping_address", "check_cancellation_fee"})
    for question in ("change my shipping address", "refund my order now", "cancel it", "reset my password"):
        assert {h.payload["intent"] for h in search.past_answers(question, limit=5)} <= allowed


def test_retriever_is_a_langchain_retriever(search):
    found = search.as_retriever().invoke("refund window")
    assert found[0].metadata["section"] == 2 and "30 days" in found[0].page_content


def test_order_numbers_do_not_change_the_intent(search):
    assert {search.intent(f"cancel order {n}")[0] for n in (1051, 2013, 9999)} == {"cancel_order"}


# ---------- the shop's items


@pytest.mark.parametrize(("typed", "first", "meant"), [
    ("kettle", "electric-kettle", ""),
    ("ketle", "electric-kettle", "kettle"),  # a typo
    ("jack", "rain-jacket", ""),  # half a word
    ("something for the rain", "folding-umbrella", ""),  # no name has these words
])
def test_items_are_found_by_name_by_meaning_and_through_a_typo(search, typed, first, meant):
    items, corrected = search.products(typed)
    assert first in items[:3] and corrected == meant


def test_nothing_is_found_for_nothing(search):
    assert search.products("  ?! ") == ([], "") and search.products("zzqx") == ([], "")


def test_similar_items_never_include_the_item_itself(search):
    near = search.similar("electric-kettle")
    assert len(near) == len(set(near)) >= 10 and "electric-kettle" not in near


# ---------- building the index


def test_a_file_that_is_locked_for_a_moment_only_slows_the_start_down(tmp_path, monkeypatch):
    """OneDrive holds files while it copies them, and the project may well live in such a folder."""
    index, broken, naps = Search(path=tmp_path / "index"), Search(path=tmp_path / "broken"), []
    monkeypatch.setattr("lineclear.search.time.sleep", naps.append)
    monkeypatch.setattr("lineclear.search.load_messages", lambda: [{"q": "hello", "intent": "greeting"}])
    save, locked = index.client._client._save, [True] * 3

    def sometimes(*args, **kwargs):
        if locked and locked.pop():
            raise PermissionError(5, "Access is denied")
        save(*args, **kwargs)

    monkeypatch.setattr(index.client._client, "_save", sometimes)
    index.build()
    assert len(naps) == 3 and index.policy("how long does a UPI refund take")[0].payload["section"] == 8
    assert index.products("kettle")[0][0] == "electric-kettle"

    def never(*args, **kwargs):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(broken.client._client, "_save", never)
    with pytest.raises(PermissionError):
        broken.build(tries=2)  # locked for good is a real error
    index.close()
    broken.close()
