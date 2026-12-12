import json

from fake_llm import reply, tool_call, tool_results
from sqlalchemy import select

from app.models import ChatMessage, Conversation, Customer, PendingAction, Subscription

UPGRADE = {"new_plan_id": "mobile-50"}
OFFER = "I can move you to Mobile 50 for 25.00 EUR a month from 1 January. Please press Confirm."


def scheduled_plan(session, name="Tomislav R."):
    return session.scalar(
        select(Subscription.scheduled_plan_id).join(Customer).where(Customer.name == name)
    )


def ask_for_upgrade(agent_for, *later_responses):
    """Tomislav (Mobile 5) asks for more data; sophiAI offers Mobile 50 and waits."""
    agent, llm, conv = agent_for(
        "Tomislav R.", tool_call("change_plan", **UPGRADE), reply(OFFER), *later_responses
    )
    return agent, llm, conv, agent.send_message(conv, "I always run out of data. More please?")


def test_change_plan_waits_for_confirmation_and_changes_nothing(agent_for, session):
    _, llm, _, answer = ask_for_upgrade(agent_for)

    assert answer.status == "awaiting_confirmation" and answer.text == OFFER
    pending = answer.pending_action
    assert pending.token and pending.tool_name == "change_plan"
    assert "to Mobile 50 (25.00 EUR/month)" in pending.summary
    [(result, is_error)] = tool_results(llm.requests[1])
    assert result["status"] == "confirmation_required" and not is_error
    assert scheduled_plan(session) is None


def test_the_token_never_reaches_the_model_or_the_history(agent_for, session):
    agent, llm, conv, answer = ask_for_upgrade(agent_for, reply("Done! Reference ADT-0001."))
    agent.confirm_action(conv, answer.pending_action.token)

    token = answer.pending_action.token
    assert len(llm.requests) == 3
    assert token not in json.dumps(llm.requests)
    stored = session.scalars(select(ChatMessage.content_json)).all()
    assert stored and not any(token in content for content in stored)


def test_tool_schemas_sent_to_the_model_have_no_confirmation_token(agent_for):
    _, llm, _, _ = ask_for_upgrade(agent_for)
    for request in llm.requests:
        assert "confirmation_token" not in json.dumps(request["tools"])
    change_plan = next(t for t in llm.requests[0]["tools"] if t["name"] == "change_plan")
    assert set(change_plan["input_schema"]["properties"]) == {"new_plan_id"}


def test_confirm_action_executes_the_change_once(agent_for, session):
    agent, llm, conv, answer = ask_for_upgrade(agent_for, reply("Done! Reference ADT-0001."))
    token = answer.pending_action.token

    done = agent.confirm_action(conv, token)
    assert (done.status, done.text) == ("answered", "Done! Reference ADT-0001.")
    assert scheduled_plan(session) == "mobile-50"
    note = llm.requests[-1]["messages"][-1]["content"][0]["text"]
    assert note.startswith("[Customer confirmed. Result: ") and '"status": "done"' in note

    again = agent.confirm_action(conv, token)  # a double click
    assert again.status == "error" and len(llm.requests) == 3  # refused before any model call
    assert session.scalars(select(PendingAction.used)).all() == [True]


def test_wrong_conversation_other_customer_and_cancel_change_nothing(agent_for, session):
    agent, llm, conv, answer = ask_for_upgrade(agent_for, reply("Okay, nothing was changed."))
    token = answer.pending_action.token
    tomislav = session.scalar(select(Customer.id).where(Customer.name == "Tomislav R."))
    marko = session.scalar(select(Customer.id).where(Customer.name == "Marko K."))

    for other_conversation in (agent.start_conversation(tomislav), agent.start_conversation(marko)):
        assert agent.confirm_action(other_conversation, token).status == "error"
    assert len(llm.requests) == 2 and scheduled_plan(session) is None

    cancelled = agent.cancel_action(conv, token)
    assert cancelled.status == "answered"
    assert llm.requests[-1]["messages"][-1]["content"][0]["text"].startswith("[Customer cancelled")
    assert agent.confirm_action(conv, token).status == "error"  # a cancelled token is dead
    assert scheduled_plan(session) is None


def test_a_confirmation_token_sent_by_the_model_is_refused(agent_for, session):
    agent, llm, conv, answer = ask_for_upgrade(agent_for)
    # Even if the model somehow knew the real token, the loop refuses the call.
    token = answer.pending_action.token
    llm.responses += [
        tool_call("change_plan", **UPGRADE, confirmation_token=token),
        reply("Please use the Confirm button."),
    ]
    agent.send_message(conv, "yes")

    [(result, is_error)] = tool_results(llm.requests[-1])
    assert is_error and result["error_code"] == "confirmation_not_allowed"
    assert scheduled_plan(session) is None


def test_a_second_action_while_one_waits_is_refused(agent_for, session):
    agent, llm, conv = agent_for(
        "Tomislav R.",
        tool_call("change_plan", **UPGRADE),
        tool_call("change_plan", new_plan_id="mobile-unlimited"),
        reply(OFFER),
    )
    answer = agent.send_message(conv, "More data please. Or unlimited?")

    [(result, is_error)] = tool_results(llm.requests[2])
    assert is_error and result["error_code"] == "one_action_at_a_time"
    assert answer.status == "awaiting_confirmation" and "Mobile 50" in answer.pending_action.summary
    assert len(session.scalars(select(PendingAction)).all()) == 1


def test_confirm_after_a_handoff_runs_nothing(agent_for, session):
    agent, llm, conv, answer = ask_for_upgrade(agent_for)
    session.get(Conversation, conv).status = "human"  # a human took over meanwhile
    session.commit()

    assert agent.confirm_action(conv, answer.pending_action.token).status == "handed_off"
    assert len(llm.requests) == 2 and scheduled_plan(session) is None
