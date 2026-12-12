import anthropic
import httpx2
from fake_llm import reply, tool_call
from sqlalchemy.orm import sessionmaker

from agent.trace import MAX_SUMMARY_CHARS, get_trace
from app.models import Base


def test_one_turn_writes_llm_and_tool_events_in_order(agent_for, engine):
    agent, _, conv = agent_for("Marko K.", tool_call("list_plans"), reply("We have six plans."))
    agent.send_message(conv, "Which plans do you have?")
    trace = get_trace(conv, sessionmaker(engine))

    assert [(e["turn"], e["step"], e["type"]) for e in trace] == [
        (1, 1, "llm_call"), (1, 2, "tool_call"), (1, 3, "llm_call"),
    ]  # fmt: skip
    for event in trace:
        assert event["latency_ms"] >= 0
        assert (event["model"], event["prompt_version"]) == ("claude-haiku-5-5", "system_v1")
    llm_calls = [e for e in trace if e["type"] == "llm_call"]
    assert all(e["input_tokens"] == 1000 and e["output_tokens"] == 50 for e in llm_calls)
    assert all(e["estimated_cost_eur"] > 0 for e in llm_calls)
    tool = trace[1]
    assert tool["tool_name"] == "list_plans" and tool["args_json"] == "{}"
    assert len(tool["result_summary"]) <= MAX_SUMMARY_CHARS + 1  # the plan list is truncated


def test_the_api_key_never_appears_in_any_stored_row(agent_for, engine, monkeypatch):
    secret = "sk-ant-api03-test-key-that-must-never-be-stored"
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    agent, _, conv = agent_for(
        "Marko K.", tool_call("get_customer"), anthropic.APIConnectionError(request=request)
    )
    agent.send_message(conv, "Hi")

    with engine.connect() as connection:
        for table in Base.metadata.sorted_tables:
            for row in connection.execute(table.select()):
                assert secret not in str(row), table.name
