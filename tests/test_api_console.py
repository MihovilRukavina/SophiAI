import pytest
from fake_llm import reply, tool_call

HEADERS = {"X-Console-Token": "test-console-token"}  # the token the api fixture sets
SUMMARY = (
    "Issue: November bill 52.40 EUR\n"
    "Cause found: data roaming in Bosnia and Herzegovina\n"
    "Customer wants: a refund\n"
    "Relevant policy: billing-policy.md §4.2"
)


def start(client, account="HR-48213") -> str:
    response = client.post("/api/conversations", json={"account_number": account})
    return response.json()["conversation_id"]


def say(client, conv, text):
    return client.post(f"/api/conversations/{conv}/messages", json={"text": text}).json()


def hand_off_marko(api) -> str:
    """Marko asks for a refund; the scripted model escalates."""
    client, llm = api
    llm.responses += [
        tool_call("escalate_to_human", reason="refund_request", summary=SUMMARY),
        reply("I've passed this to a colleague who can decide on a credit."),
    ]
    conv = start(client)
    assert say(client, conv, "I want a refund for November!")["status"] == "handed_off"
    return conv


def console_get(client, path):
    response = client.get(f"/api/console{path}", headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def console_post(client, path, body=None):
    return client.post(f"/api/console{path}", json=body or {}, headers=HEADERS)


@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/api/console/stats"),
        ("get", "/api/console/handoffs"),
        ("get", "/api/console/conversations/x"),
        ("post", "/api/console/conversations/x/reply"),
        ("post", "/api/console/conversations/x/return-to-ai"),
        ("post", "/api/console/handoffs/1/resolve"),
    ],
)
def test_every_console_endpoint_needs_the_token(api, method, path):
    client, _ = api
    for headers in ({}, {"X-Console-Token": "wrong"}, {"X-Console-Token": ""}):
        response = client.request(method, path, json={"text": "hi"}, headers=headers)
        assert response.status_code == 401


def test_a_handoff_appears_in_the_queue_with_its_summary(api):
    client, _ = api
    conv = hand_off_marko(api)

    [item] = console_get(client, "/handoffs?status=waiting")
    assert (item["conversation_id"], item["customer_name"]) == (conv, "Marko K.")
    assert item["reason"] == "refund_request"
    assert item["preview"] == "I want a refund for November!"
    assert item["waiting_seconds"] >= 0

    detail = console_get(client, f"/conversations/{conv}")
    assert detail["status"] == "human"
    assert detail["customer"] == {
        "name": "Marko K.", "account_number": "HR-48213", "plan": "Mobile 10", "city": "Zagreb",
    }  # fmt: skip
    assert detail["handoff"]["parts"] == {
        "Issue": "November bill 52.40 EUR",
        "Cause found": "data roaming in Bosnia and Herzegovina",
        "Customer wants": "a refund",
        "Relevant policy": "billing-policy.md §4.2",
    }
    assert "escalate_to_human" in [step["tool_name"] for step in detail["trace"]]
    last = detail["messages"][-1]  # the console sees the note as written, not the public text
    assert (last["sender"], last["text"]) == ("system", "[Handed off to a human agent.]")


def test_a_human_reply_needs_human_status_and_reaches_the_customer(api):
    client, llm = api
    llm.responses.append(reply("Hello!"))
    ai_conv = start(client, "HR-71520")
    say(client, ai_conv, "Hi")
    assert (
        console_post(client, f"/conversations/{ai_conv}/reply", {"text": "Hi"}).status_code == 409
    )
    assert console_post(client, "/conversations/nope/reply", {"text": "Hi"}).status_code == 404

    conv = hand_off_marko(api)
    sent = console_post(client, f"/conversations/{conv}/reply", {"text": "I added a credit."})
    assert sent.status_code == 200

    last = client.get(f"/api/conversations/{conv}/messages").json()[-1]
    assert (last["sender"], last["text"]) == ("human_agent", "I added a credit.")


def test_return_to_ai_feeds_the_human_reply_back_to_the_model(api):
    client, llm = api
    conv = hand_off_marko(api)
    console_post(client, f"/conversations/{conv}/reply", {"text": "I added a 19.45 EUR credit."})

    assert console_post(client, f"/conversations/{conv}/return-to-ai").json() == {"status": "ai"}
    assert console_get(client, "/handoffs?status=waiting") == []
    assert console_post(client, f"/conversations/{conv}/return-to-ai").status_code == 409

    calls = len(llm.requests)
    llm.responses.append(reply("Glad that's sorted! Anything else?"))
    assert say(client, conv, "Thanks!")["status"] == "answered"
    assert len(llm.requests) == calls + 1
    sent = llm.requests[-1]["messages"]
    assert {
        "role": "assistant",
        "content": [{"type": "text", "text": "[Human agent] I added a 19.45 EUR credit."}],
    } in sent
    assert all(m["role"] in ("user", "assistant") for m in sent)


def test_resolve_closes_the_conversation(api):
    client, _ = api
    conv = hand_off_marko(api)
    [item] = console_get(client, "/handoffs")

    resolved = console_post(client, f"/handoffs/{item['handoff_id']}/resolve")
    assert resolved.json() == {"status": "closed"}
    assert console_get(client, f"/conversations/{conv}")["status"] == "closed"
    assert console_get(client, "/handoffs?status=resolved")[0]["handoff_id"] == item["handoff_id"]
    customer = client.post(f"/api/conversations/{conv}/messages", json={"text": "Hello?"})
    assert customer.status_code == 409
    assert console_post(client, f"/handoffs/{item['handoff_id']}/resolve").status_code == 409
    assert console_post(client, "/handoffs/999/resolve").status_code == 404


def test_stats(api):
    client, llm = api
    assert console_get(client, "/stats") == {
        "conversations_today": 0, "resolved_by_ai_pct": None, "waiting_for_human": 0,
    }  # fmt: skip

    llm.responses += [reply("Your bill is 14.50 EUR."), reply("You're on Mobile 10.")]
    say(client, start(client, "HR-52107"), "My bill?")
    say(client, start(client, "HR-71520"), "My plan?")
    start(client, "HR-60394")  # opened but never used: not counted
    hand_off_marko(api)

    stats = console_get(client, "/stats")
    assert stats == {"conversations_today": 3, "resolved_by_ai_pct": 66.7, "waiting_for_human": 1}
