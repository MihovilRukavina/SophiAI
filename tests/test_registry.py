import json

from tools.context import ToolContext
from tools.registry import TOOLS, anthropic_tool_definitions, execute_tool

ACTION_TOOLS = {"change_plan", "reschedule_technician", "open_ticket"}


def test_every_tool_has_a_unique_name_and_a_description():
    assert len({tool.name for tool in TOOLS}) == len(TOOLS) == 10
    assert all(tool.description.strip() for tool in TOOLS)


def test_anthropic_tool_definitions_are_valid():
    for definition in anthropic_tool_definitions():
        assert set(definition) == {"name", "description", "input_schema"}
        assert definition["input_schema"]["type"] == "object"
        json.dumps(definition)


def test_no_tool_lets_the_llm_choose_the_customer():
    for definition in anthropic_tool_definitions():
        assert "customer_id" not in json.dumps(definition["input_schema"]), definition["name"]


def test_customer_id_in_the_arguments_is_refused(ctx_for):
    result = execute_tool("get_customer", {"customer_id": 1}, ctx_for("Marko K."))
    assert result["error_code"] == "invalid_arguments"


def test_only_action_tools_require_confirmation():
    assert {tool.name for tool in TOOLS if tool.requires_confirmation} == ACTION_TOOLS
    for tool in TOOLS:
        has_token = "confirmation_token" in tool.input_model.model_json_schema()["properties"]
        assert has_token == tool.requires_confirmation, tool.name


def test_unknown_tool_and_invalid_arguments_return_errors(ctx_for):
    ctx = ctx_for("Marko K.")
    assert execute_tool("delete_everything", {}, ctx)["error_code"] == "unknown_tool"
    for name, args in [
        ("get_bill_breakdown", {"month": "November"}),
        ("list_plans", {"plan_type": "business"}),
        ("change_plan", {}),
        ("check_outage", None),
    ]:
        result = execute_tool(name, args, ctx)
        assert (result["ok"], result["error_code"]) == (False, "invalid_arguments"), name
        assert result["message"]


def test_a_crashing_tool_returns_an_error_instead_of_raising(session):
    ctx = ToolContext(session, customer_id=999_999, conversation_id="conv-x")
    assert execute_tool("get_customer", {}, ctx)["error_code"] == "internal_error"


def test_read_tool_results_are_json_serialisable(ctx_for):
    ctx = ctx_for("Petra V.")
    for tool in TOOLS:
        if not tool.requires_confirmation and tool.name != "escalate_to_human":
            json.dumps(execute_tool(tool.name, {}, ctx))
