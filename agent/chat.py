"""Chat with sophiAI in the terminal as one seeded customer (uses data/sophiai.db).

Run from the project root:  python -m agent.chat --account HR-48213
Commands: /confirm and /cancel when sophiAI asks you to confirm, /trace, /quit.
"""

import argparse
import logging
import sys

from sqlalchemy import select

from agent.agent import AgentReply, SophiAgent, default_client
from agent.trace import get_trace
from app.db import SessionLocal
from app.models import Customer


def show_reply(reply: AgentReply) -> None:
    print(f"\nsophiAI> {reply.text}")
    if reply.status == "awaiting_confirmation":
        print(f"\n  [Confirm?] {reply.pending_action.summary}\n  Type /confirm or /cancel.")
    elif reply.status != "answered":
        print(f"  [{reply.status}]")
    print()


def show_trace(conversation_id: str) -> None:
    events = get_trace(conversation_id)
    for e in events:
        tokens = f" in={e['input_tokens']} out={e['output_tokens']}" if e["input_tokens"] else ""
        latency = f" {e['latency_ms']}ms" if e["latency_ms"] is not None else ""
        print(f"  {e['turn']}.{e['step']:<2} {e['type']:<12} {e['tool_name'] or '':<22}"
              f"{latency}{tokens}  {(e['result_summary'] or '')[:90]}")  # fmt: skip
    cost = sum(e["estimated_cost_eur"] or 0 for e in events)
    print(f"  model {events[0]['model'] if events else '-'}, estimated cost {cost:.5f} EUR\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat with sophiAI as a seeded customer.")
    parser.add_argument("--account", required=True, help="account number, e.g. HR-48213")
    account = parser.parse_args().account
    logging.basicConfig(level=logging.WARNING)  # shows API errors in the terminal

    with SessionLocal() as session:
        customer = session.scalars(
            select(Customer).where(Customer.account_number == account)
        ).first()
        if customer is None:
            sys.exit(f"No customer {account}. Did you run python -m app.seed?")
        name, customer_id = customer.name, customer.id

    agent = SophiAgent(default_client(), SessionLocal)
    conversation_id = agent.start_conversation(customer_id)
    print(f"sophiAI chat as {name} ({account}). Commands: /confirm /cancel /trace /quit\n")
    pending = None
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text == "/quit":
            break
        if text == "/trace":
            show_trace(conversation_id)
            continue
        if text in ("/confirm", "/cancel"):
            if pending is None:
                print("Nothing to confirm right now.\n")
                continue
            answer = agent.confirm_action if text == "/confirm" else agent.cancel_action
            reply = answer(conversation_id, pending.token)
        else:
            reply = agent.send_message(conversation_id, text)
        pending = reply.pending_action  # a new message drops an unanswered Confirm button
        show_reply(reply)


if __name__ == "__main__":
    main()
