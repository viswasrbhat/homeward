"""Create the handover agent in your Lyzr account.

    python -m lineclear.lyzr

Needs LYZR_API_KEY in .env. Prints the LYZR_AGENT_ID line to add next to it.
"""

import sys

import httpx

from . import config, handover


def payload(model: str = "gemini-4-hydrogen") -> dict:
    schema = handover.Note.model_json_schema()
    schema["additionalProperties"] = False
    return {
        "name": "Homeward handover writer",
        "description": "Turns one support chat into a three-line handover note.",
        "agent_role": handover.ROLE,
        "agent_goal": handover.GOAL,
        "agent_instructions": handover.INSTRUCTIONS,
        "provider_id": "google",
        "model": model,
        "temperature": 1.0,
        "top_p": 1.0,
        "tools": [],
        "features": [],
        "response_format": {"type": "json_schema", "json_schema": {"name": "handover", "strict": True, "schema": schema}},
        "store_messages": False,
    }


def main() -> None:
    settings = config.load()
    if not settings.lyzr_key:
        sys.exit("Add LYZR_API_KEY to .env first. Get one at studio.lyzr.ai under Account, API keys.")
    reply = httpx.post(f"{handover.LyzrWriter.BASE}/agents/", json=payload(), headers={"x-api-key": settings.lyzr_key}, timeout=30)
    if reply.is_error:
        sys.exit(f"Lyzr said {reply.status_code}: {reply.text[:300]}")
    print(f"LYZR_AGENT_ID={reply.json()['agent_id']}")


if __name__ == "__main__":
    main()
