"""The real Gemini adapter against a local stand-in for Google's API.

This checks the request format, the tool loop and what happens at a quota limit.
It says nothing about how well the model answers. evals/run.py does that.
"""

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from evals.router import RouterPlanner
from lineclear.agent import ModelPlanner, load_model
from lineclear.tools import HELP


class FakeGoogle:
    def __init__(self):
        self.seen, self.script, self.down, self.slow, self.limit = [], [], set(), set(), 99
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                model = self.path.split("/models/gemini-4-")[1].split(":")[0]
                outer.seen.append((model, body))
                if model in outer.down or len(outer.seen) > outer.limit:
                    return self.send(429, {"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}})
                if model in outer.slow:
                    time.sleep(1.5)
                    return self.send(503, {"error": {"code": 503, "message": "High demand", "status": "UNAVAILABLE"}})
                self.send(200, {"candidates": [{"content": {"role": "model", "parts": outer.script.pop(0)}, "finishReason": "STOP", "index": 0}],
                                "usageMetadata": {"promptTokenCount": 9, "candidatesTokenCount": 9, "totalTokenCount": 18}, "modelVersion": model})

            def send(self, status, data):
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def planner(self, **timing):
        main, spare = (load_model(f"google_genai:gemini-4-{n}", google_api_key="none", base_url=self.url) for n in ("main", "spare"))
        return ModelPlanner(main, [spare], **timing)


def use(name, **args):
    return {"functionCall": {"name": name, "args": args}, "thoughtSignature": "c2lnbmVk"}


@pytest.fixture
def google():
    fake = FakeGoogle()
    yield fake
    fake.server.shutdown()


def test_full_tool_loop(make, google):
    google.script = [
        [use("search_policy", query="damaged item refund")],
        [use("create_refund_request", order_id=1047, reason="damaged")],
        [{"text": "Your refund of ₹1,899 is waiting for approval."}],
    ]
    desk = make(google.planner())
    answer = desk.chat("asha", "1047 came dented")
    assert answer["text"] == "Your refund of ₹1,899 is waiting for approval."
    assert answer["extra"]["planner"] == "model"
    assert [s["tool"] for s in answer["extra"]["steps"]] == ["get_order", "search_policy", "create_refund_request"]
    assert [r["order_id"] for r in desk.queue()["requests"]] == [1047]

    first, last = google.seen[0][1], google.seen[-1][1]
    declared = {f["name"]: f for t in first["tools"] for f in t["functionDeclarations"]}
    assert set(declared) == {"list_orders", "get_order", "search_policy", "search_past_answers",
                             "create_refund_request", "create_cancellation_request", "escalate"}
    assert "customer" not in json.dumps(declared["create_refund_request"]["parameters"]).replace("customer's", "")
    assert "Asha Rao" in json.dumps(first["systemInstruction"], ensure_ascii=False)
    assert first["generationConfig"]["thinkingConfig"] == {"thinking_level": "LOW"}
    sent_back = [p for c in last["contents"] for p in c["parts"]]
    assert [p["functionResponse"]["name"] for p in sent_back if "functionResponse" in p] == ["get_order", "search_policy", "create_refund_request"]
    assert all(p.get("thoughtSignature") for p in sent_back if "functionCall" in p), "Gemini 3 and later need these returned"


def test_the_time_limit_is_one_google_accepts():
    assert load_model("google_genai:gemini-4-main", google_api_key="none").timeout >= 10


def test_quota_limit_moves_to_the_spare_model(make, google):
    google.down = {"main"}
    google.script = [[{"text": "Which order is it?"}]]
    answer = make(google.planner()).chat("asha", "I need help")
    assert (answer["text"], answer["extra"]["planner"]) == ("Which order is it?", "model")
    assert [m for m, _ in google.seen] == ["main", "spare"]


def test_a_slow_model_is_overtaken_by_the_spare(make, google):
    google.slow = {"main"}
    google.script = [[{"text": "Which order is it?"}]]
    desk, started = make(google.planner(patience=0.2)), time.monotonic()
    answer = desk.chat("asha", "I need help")
    assert (answer["text"], answer["extra"]["planner"]) == ("Which order is it?", "model")
    assert time.monotonic() - started < 1.4


def test_nobody_waits_past_the_limit(make, google):
    google.slow = {"main", "spare"}
    desk, started = make(google.planner(patience=0.2, limit=0.6)), time.monotonic()
    answer = desk.chat("asha", "refund order 1047")
    assert answer["extra"]["planner"] == "basic" and "sent for approval" in answer["text"]
    assert time.monotonic() - started < 1.4


@pytest.mark.parametrize("rest, asked, planner", [(60, 2, "basic"), (0, 3, "model")])
def test_after_a_total_failure_the_models_rest(make, google, rest, asked, planner):
    google.down = {"main", "spare"}
    desk = make(google.planner(rest=rest))
    desk.chat("asha", "refund order 1047")
    google.down, google.script = set(), [[{"text": "Order 1056 is on its way."}]]
    assert desk.chat("asha", "where is 1056?")["extra"]["planner"] == planner
    assert len(google.seen) == asked


def test_instructions_read_out_loud_never_reach_the_customer(make, google):
    google.script = [[{"text": "Your job is orders, refunds, deliveries, payments, accounts, complaints and how the shop works."}]]
    answer = make(google.planner()).chat("asha", "can I open a pro account for my daughter?")
    assert answer["text"] == HELP["create_account"]


def test_both_models_down_still_answers(make, google):
    google.down = {"main", "spare"}
    answer = make(google.planner()).chat("asha", "refund order 1047")
    assert answer["extra"]["planner"] == "basic" and "sent for approval" in answer["text"]


def test_the_first_call_already_has_the_facts(make, google):
    google.script = [[use("create_refund_request", order_id=1047, reason="damaged")], [{"text": "Sent for approval."}]]
    answer = make(google.planner()).chat("asha", "refund order 1047, it came dented")
    told = json.dumps(google.seen[0][1]["contents"], ensure_ascii=False)
    assert "Electric kettle" in told and len(google.seen) == 2
    assert [s["tool"] for s in answer["extra"]["steps"]] == ["get_order", "create_refund_request"]


def test_the_customers_words_stay_out_of_the_system_prompt(make, google):
    google.script = [[{"text": "Within 30 days."}]]
    make(google.planner()).chat("asha", "How long do I have to ask for a refund? xyzzy")
    system = json.dumps(google.seen[0][1]["systemInstruction"], ensure_ascii=False)
    assert "Homeward" in system and "xyzzy" not in system


@pytest.mark.parametrize("said, told", [
    ("ऑर्डर 1047 खराब निकला", "Devanagari"),
    ("ಆರ್ಡರ್ 1051 ರದ್ದು ಮಾಡಿ", "Kannada script"),
    ("ஆர்டர் 1047 எங்கே?", "language and script of the customer"),
    ("bhai 1056 kab aayega?", "Hindi typed in English letters"),
    ("where is 1056?", "Answer in English."),
    ("café order 1056?", "Answer in English."),
])
def test_the_reply_language_is_chosen_by_code(make, google, said, told):
    google.script = [[{"text": "ok"}]]
    make(google.planner()).chat("asha", said)
    assert told in json.dumps(google.seen[0][1]["systemInstruction"], ensure_ascii=False)


def test_an_answer_to_the_models_question_survives_losing_the_model(make, google):
    google.script, google.limit = [[{"text": "Which order would you like a refund for?"}]], 1
    desk = make(google.planner())
    desk.chat("asha", "I want a refund")
    assert "sent for approval" in desk.chat("asha", "Order 1047")["text"]


def test_model_lost_after_reading_still_finishes_the_job(make, google):
    google.script, google.limit = [[use("get_order", order_id=1047)]], 1
    desk = make(google.planner())
    answer = desk.chat("asha", "refund order 1047, it came dented")
    assert answer["extra"]["planner"] == "basic" and "sent for approval" in answer["text"]
    assert [r["order_id"] for r in desk.queue()["requests"]] == [1047]


def test_model_lost_after_asking_says_what_was_sent(make, google):
    google.script = [[use("get_order", order_id=1047)], [use("create_refund_request", order_id=1047, reason="damaged")]]
    google.limit = 2
    desk = make(google.planner())
    answer = desk.chat("asha", "refund order 1047, it came dented")
    assert answer["text"].startswith("Refund for order 1047 sent for approval")
    assert len(desk.queue()["requests"]) == 1 and not desk.queue()["refused"]


def test_earlier_messages_are_sent_as_plain_chat(make, google):
    google.script = [[{"text": "Which order is it?"}], [{"text": "Thanks."}]]
    desk = make(google.planner())
    desk.chat("asha", "I need help")
    desk.chat("asha", "1047")
    turns = [(c["role"], c["parts"][0]["text"]) for c in google.seen[-1][1]["contents"] if "text" in c["parts"][0]]
    assert turns == [("user", "I need help"), ("model", "Which order is it?"), ("user", "1047")]


def test_router_sends_each_part_to_its_specialist(make, google):
    google.script = [
        [{"text": '{"desks": ["orders", "help"]}'}],
        [use("get_order", order_id=1056)], [{"text": "Order 1056 is on its way."}],
        [use("search_policy", query="UPI refund time")], [{"text": "UPI refunds take 1 to 2 working days."}],
    ]
    planner = RouterPlanner(load_model("google_genai:gemini-4-main", google_api_key="none", base_url=google.url))
    answer = make(planner).chat("asha", "Where is 1056? And how long do UPI refunds take?")
    assert answer["text"] == "Order 1056 is on its way. UPI refunds take 1 to 2 working days."
    offered = [{f["name"] for t in body["tools"] for f in t["functionDeclarations"]} for _, body in google.seen if "tools" in body]
    assert "search_policy" not in offered[0] and "create_refund_request" not in offered[-1]
