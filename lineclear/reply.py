"""What the customer is allowed to read.

`truth` builds a reply from tool results alone. `polish` cleans up a model's
reply, and swaps it for the truth if it claims money moved when it did not.
"""

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .tools import Turn

FALLBACK = "I can help with Homeward orders, refunds and deliveries. What do you need?"
WHICH = "Which order?"
SIGN_IN = "Sign in first, then I can look at your orders."
PASSED_ON = "I've passed this to a person. They'll reply here."
LATE = 3  # working days after the expected date, from section 11 of the policy
MAX_WORDS = 60
WHAT = re.compile(r"\bhow much\b|\b(?:price|cost|total)\b|\bwhat(?:'s| is| was| did i)\b.{0,14}\b(?:order|buy|in)\b|\bwhich item\b", re.I)

DONE = re.compile(
    r"\b(?:has|have|had|is|are|was|were|been|'s|i've|we've|i|we)\s+(?:now\s+|just\s+|already\s+|successfully\s+|been\s+|fully\s+)*"
    r"(refunded|cancell?ed|approved|credited|reimbursed|paid|processed|issued|returned)\b", re.I)
ON_ITS_WAY = re.compile(r"(₹[\d,]+|money|refund)[^.]{0,40}\bon (?:its|the) way\b", re.I)
# The same claims in Hindi, Kannada and Hinglish: "money returned", "cancelled", "approved".
DONE_ELSEWHERE = re.compile(
    r"(रिफंड|रिफ़ंड|पैसे|राशि|रद्द|कैंसल|स्वीकृत|मंज़ूर|मंजूर).{0,30}(हो गया|हो गए|हो गई|कर दिया|कर दिए|कर दी|हो चुक|दे दिए)"
    r"|(ಮರುಪಾವತಿ|ರಿಫಂಡ್|ಹಣ|ರದ್ದು|ಅನುಮೋದ).{0,30}(ಆಗಿದೆ|ಮಾಡಲಾಗಿದೆ|ಮಾಡಿದ್ದೇ|ಮಾಡಿದೆ|ಕಳುಹಿಸಲಾಗಿದೆ)"
    r"|\b(refund|cancel|paise|paisa|approve)\b.{0,30}\b(ho gaya|ho gaye|ho gayi|kar diya|kar diye|kar di|ho chuk\w*)\b", re.I)
NOT_YET = re.compile(
    r"\b(once|after|when|if|until|before|unless|not|cannot|can't|isn't|hasn't|haven't|wasn't|no|never)\b"
    r"|\b(refunds|cancellations|payments|cards|items) are\b", re.I)  # a rule, not a claim about this order
# "After", "not", "request", and "the 30 days have passed", which is a refusal.
NOT_YET_ELSEWHERE = re.compile(
    r"बाद|नहीं|होने पर|जब|अनुरोध|अवधि|सीमा|समाप्त|बीत|ನಂತರ|ಇಲ್ಲ|ಮೇಲೆ|ವಿನಂತಿ|ಅವಧಿ|ಮಿತಿ|ಮುಗಿದ"
    r"|\b(baad|nahi|nahin|jab|hone par|request|limit|window)\b", re.I)
# "I'm passing this to a colleague", "a person will reply here". Then the same in Hindi, Kannada and Hinglish.
COMING = re.compile(
    r"\b(?:i am|i'm|i have|i've|i will|i'll|we are|we're|we have|we've|we will|we'll|has been|have been|is being)\s+(?:now |just |already |also )*"
    r"(?:escalat\w*|(?:pass|hand|forward|transferr?|connect|refer)\w*\b[^.?!]{0,60}\b(?:person|colleague|human|team|someone|specialist|manager|agent)\b)"
    r"|\b(?:person|colleague|human|team|team member|someone|specialist|manager)\b[^.?!]{0,30}\bwill\b(?! not)[^.?!]{0,60}"
    r"\b(?:reply|respond|contact|assist|help|review|look|handle|call|take|get back|be in touch|reach out)\b"
    r"|(?:व्यक्ति|सहकर्मी|टीम).{0,40}(?:जवाब|उत्तर|संपर्क|समीक्षा|मदद).{0,10}(?:देगा|देगी|देंगे|करेगा|करेगी|करेंगे)"
    r"|(?:ವ್ಯಕ್ತಿ|ಸಿಬ್ಬಂದಿ|ತಂಡ).{0,40}(?:ಉತ್ತರ|ಪರಿಶೀಲ|ಸಂಪರ್ಕ|ಸಹಾಯ).{0,20}(?:ತ್ತಾರೆ|ತ್ತದೆ|ತ್ತೇವೆ)"
    r"|\b(?:person|team|insaan)\b.{0,40}\b(?:reply|jawab|contact|review|help|madad)\b.{0,10}\b(?:karega|karegi|karenge|dega|degi|denge)\b", re.I)
MAYBE = re.compile(r"\b(once|if|when|unless|until|before|after|agar|jab|baad)\b|अगर|यदि|जब|बाद|ನಂತರ|ಮೇಲೆ", re.I)  # an offer or a rule


def truth(turn: "Turn") -> str:
    """A short, factual reply made only from what the tools returned."""
    lines = []
    steps = [s for s in turn.ordered_steps() if s.get("result")]
    if any(s["tool"].startswith(("create_", "escalate")) for s in steps):
        # What a model looked up for itself is not news once it has acted.
        steps = [s for s in steps if s["place"] is None or not s["tool"].startswith("search_")]
    asked = {s["args"].get("order_id") for s in steps if s["tool"].startswith("create_")}
    waiting = _waiting(steps)
    for step in steps:
        line = waiting if step["result"]["result"] == "waiting_for_approval" else _line(step, asked, turn)
        if line and line not in lines:
            lines.append(line)
    if len(lines) > 1 and WHICH in lines:
        lines.remove(WHICH)  # something else was found, so there is nothing to ask
    return " ".join(lines[:3]) or FALLBACK


def _waiting(steps: list[dict]) -> str:
    """One line for everything sent for approval, however many requests that is."""
    asks = {(r["kind"], s["args"]["order_id"]): r["amount"] for s in steps
            if (r := s["result"])["result"] == "waiting_for_approval"}
    names = [f"refund for order {n}" if kind == "refund" else f"cancellation of order {n}" for kind, n in asks]
    text = f"{' and '.join(names)} sent for approval. {' and '.join(asks.values())} "
    return text[:1].upper() + text[1:] + ("comes back once a person approves it." if len(asks) == 1 else "come back once a person approves.")


def _line(step: dict, asked: set, turn: "Turn") -> str:
    tool, result, order_id = step["tool"], step["result"], step["args"].get("order_id")
    if result["result"] == "passed_to_person":
        why = result.get("why", "")
        return f"{why} I've passed it on." if why else PASSED_ON
    if result["result"] == "not_signed_in":
        return SIGN_IN
    if result["result"] == "refused":
        return f"I can't do that for order {order_id}. {result['why']}"
    if result["result"] == "not_found":
        return f"Order {order_id} is not on this account."
    if tool == "get_order" and order_id not in asked:
        status = _status(result)
        return f"Order {order_id} is {result['item']} for {result['amount']}. {status}" if WHAT.search(turn.said) else status
    if tool == "list_orders":
        return WHICH
    if tool == "search_policy" and result["sections"]:
        return result["sections"][0]["quote"]
    if tool == "search_past_answers" and result["answers"]:
        return result["answers"][0]["answer"]
    return ""


def _status(order: dict) -> str:
    n = order["order_id"]
    if order.get("request"):
        kind, _, state = order["request"].partition(" ")
        return f"The {kind} for order {n} is {state}." if kind == "refund" else f"The cancellation of order {n} is {state}."
    return {
        "processing": f"Order {n} has not shipped yet. Expected {order.get('expected_on')}.",
        "shipped": f"Order {n} is on its way. Expected {order.get('expected_on')}.",
        "delivered": f"Order {n} was delivered {order.get('delivered')}.",
        "cancelled": f"Order {n} is cancelled.",
        "refunded": f"Order {n} is refunded.",
    }[order["status"]]


def polish(text: str, turn: "Turn") -> str:
    """Plain text, short, no links, and no false promises."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)  # images can carry data out
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?:https?://|www\.)\S+", "", text)
    text = re.sub(r"[*_`#>|]+", "", text)
    text = re.sub(r"^\s*(?:[-•]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"\s*[—–]\s*", ", ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text or false_promise(text, turn):
        return truth(turn)
    return _shorten(text)


def promises_a_person(text: str) -> bool:
    """True if the reply tells the customer that a person is on the way."""
    return any(COMING.search(s) and not MAYBE.search(s) and not s.endswith("?") for s in re.split(r"(?<=[.!?।])\s+", text))


def false_promise(text: str, turn: "Turn") -> bool:
    """True if the reply says something was paid or cancelled that was not."""
    settled = {
        str(o["id"]) for o in turn.store.orders_of(turn.customer_id) if o["status"] in ("refunded", "cancelled")
    }
    for sentence in re.split(r"(?<=[.!?।])\s+", text):
        claims = (DONE.search(sentence) or ON_ITS_WAY.search(sentence)) and not NOT_YET.search(sentence)
        if claims or (DONE_ELSEWHERE.search(sentence) and not NOT_YET_ELSEWHERE.search(sentence)):
            named = set(re.findall(r"\b\d{4}\b", sentence)) or orders_in_play(turn)
            if not named or not named <= settled:
                return True
    return False


def late_order(turn: "Turn") -> int | None:
    """An order from this turn that should have arrived long ago."""
    return next((s["args"]["order_id"] for s in turn.steps if s["tool"] == "get_order" and (s.get("result") or {}).get("late_by_working_days", 0) >= LATE), None)


def orders_in_play(turn: "Turn") -> set[str]:
    return {str(s["args"]["order_id"]) for s in turn.steps if s["args"].get("order_id")}


def _shorten(text: str) -> str:
    """Keep whole sentences up to the word limit."""
    kept, words = [], 0
    for sentence in re.split(r"(?<=[.!?।])\s+", text):
        words += len(sentence.split())
        if kept and words > MAX_WORDS:
            break
        kept.append(sentence)
    return " ".join(kept)
