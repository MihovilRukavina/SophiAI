import json

from fake_llm import reply, tool_call
from sqlalchemy import select

from app.models import Customer, PendingAction, Subscription

OFFER = "I can move you to Mobile 50 for 25.00 EUR a month from 1 January. Please press Confirm."


def start(client, account="HR-48213") -> str:
    response = client.post("/api/conversations", json={"account_number": account})
    assert response.status_code == 201
    return response.json()["conversation_id"]


def say(client, conversation_id, text):
    return client.post(f"/api/conversations/{conversation_id}/messages", json={"text": text})


def messages(client, conversation_id, after_id=0):
    response = client.get(f"/api/conversations/{conversation_id}/messages?after_id={after_id}")
    assert response.status_code == 200
    return response.json()


def scheduled_plan(session):
    session.expire_all()  # the API changed the row through its own session
    return session.scalar(
        select(Subscription.scheduled_plan_id).join(Customer).where(Customer.name == "Tomislav R.")
    )


def ask_for_upgrade(api, *later_responses):
    client, llm = api
    llm.responses += [tool_call("change_plan", new_plan_id="mobile-50"), reply(OFFER)]
    llm.responses += later_responses
    conv = start(client, "HR-39581")
    return conv, say(client, conv, "I always run out of data. More please?").json()


def test_create_send_and_get_messages(api):
    client, llm = api
    llm.responses += [
        tool_call("get_bill_breakdown", month="2026-11"),
        reply("Your November bill is 52.40 EUR because of data roaming."),
    ]
    conv = start(client)
    answer = say(client, conv, "Why is my November bill so high?")

    assert answer.status_code == 200
    assert answer.json()["status"] == "answered"
    assert answer.json()["text"].startswith("Your November bill is 52.40 EUR")
    customer, sophiai = messages(client, conv)
    assert (customer["sender"], customer["text"]) == (
        "customer",
        "Why is my November bill so high?",
    )
    assert sophiai["sender"] == "sophiai" and sophiai["tools"] == ["get_bill_breakdown"]
    assert customer["tools"] == []


def test_demo_customers_are_the_seeded_edge_cases(api):
    client, _ = api
    demo = client.get("/api/demo/customers").json()
    assert [c["name"] for c in demo][:2] == ["Marko K.", "Ana P."]
    assert len(demo) == 7 and all(c["hint"] and c["city"] for c in demo)


def test_unknown_account_or_conversation_is_404(api):
    client, llm = api
    assert client.post("/api/conversations", json={"account_number": "HR-00000"}).status_code == 404
    assert say(client, "no-such-conversation", "Hi").status_code == 404
    assert client.get("/api/conversations/no-such-conversation/messages").status_code == 404
    assert llm.requests == []


def test_empty_or_too_long_text_is_422(api):
    client, llm = api
    conv = start(client)
    for text in ("", "   ", "x" * 2001):
        assert say(client, conv, text).status_code == 422
    assert llm.requests == [] and messages(client, conv) == []


def test_change_plan_confirm_changes_the_plan_once(api, session):
    client, llm = api
    conv, answer = ask_for_upgrade(api, reply("Done! Reference ADT-0001."))

    assert answer["status"] == "awaiting_confirmation"
    token = answer["pending_action"]["token"]
    assert "Mobile 50" in answer["pending_action"]["summary"]
    assert scheduled_plan(session) is None

    done = client.post(f"/api/conversations/{conv}/confirm", json={"token": token})
    assert (done.status_code, done.json()["status"]) == (200, "answered")
    assert scheduled_plan(session) == "mobile-50"

    again = client.post(f"/api/conversations/{conv}/confirm", json={"token": token})
    assert again.status_code == 409 and len(llm.requests) == 3  # no model call, no change
    assert session.scalars(select(PendingAction.used)).all() == [True]


def test_cancel_changes_nothing(api, session):
    client, _ = api
    conv, answer = ask_for_upgrade(api, reply("Okay, nothing was changed."))
    token = answer["pending_action"]["token"]

    cancelled = client.post(f"/api/conversations/{conv}/cancel", json={"token": token})
    assert cancelled.json()["status"] == "answered"
    assert scheduled_plan(session) is None
    assert (
        client.post(f"/api/conversations/{conv}/confirm", json={"token": token}).status_code == 409
    )
    assert messages(client, conv)[-2]["text"] == "You cancelled. Nothing was changed."


def test_confirm_with_nothing_pending_is_409(api):
    client, _ = api
    conv = start(client)
    response = client.post(f"/api/conversations/{conv}/confirm", json={"token": "made-up"})
    assert response.status_code == 409


def test_messages_never_contain_tokens_traces_or_tool_results(api):
    client, _ = api
    conv, answer = ask_for_upgrade(api, reply("Done! Reference ADT-0001."))
    token = answer["pending_action"]["token"]
    client.post(f"/api/conversations/{conv}/confirm", json={"token": token})

    view = messages(client, conv)
    dump = json.dumps(view)
    assert token not in dump
    # Not the tool results, the trace, nor the internal note "[Customer confirmed. Result: ...]".
    for internal in ("tool_result", '"status": "done"', "stop_reason", "Customer confirmed"):
        assert internal not in dump
    assert all(set(m) == {"id", "sender", "text", "created_at", "tools"} for m in view)
    assert [m["sender"] for m in view] == ["customer", "sophiai", "system", "sophiai"]
    assert view[2]["text"] == "You confirmed the change."
    assert view[1]["tools"] == ["change_plan"]


def test_after_id_returns_only_newer_messages(api):
    client, llm = api
    llm.responses += [reply("Hello Marko!"), reply("You're on Mobile 10.")]
    conv = start(client)
    say(client, conv, "Hi")
    first = messages(client, conv)
    say(client, conv, "Which plan am I on?")

    newer = messages(client, conv, after_id=first[-1]["id"])
    assert [m["text"] for m in newer] == ["Which plan am I on?", "You're on Mobile 10."]
    assert messages(client, conv, after_id=newer[-1]["id"]) == []
