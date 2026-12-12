"""Every sophiAI tool in one list, plus the two functions the agent loop needs.

The Pydantic input model is the single source of truth for each tool: it validates the
LLM's arguments AND produces the JSON schema the LLM sees, so the two cannot drift apart.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from tools import actions, escalation, rag_search, read
from tools.context import ToolContext, error

log = logging.getLogger(__name__)

TWO_STEPS = (
    " Two steps: call it first WITHOUT confirmation_token to get a summary and a token, show "
    "the summary to the customer, and call it again with the token and exactly the same "
    "arguments only after the customer clearly says yes."
)
AGENT_CONFIRMATION = (
    " Call it once: it changes nothing by itself. The system then shows the customer a Confirm "
    "button and runs the action only if they press it."
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[ToolContext, BaseModel], dict]
    requires_confirmation: bool = False


TOOLS = [
    ToolSpec(
        name="get_customer",
        description="Get the profile of the customer in this conversation: account number, "
        "name, city, preferred language (en or hr) and phone. Use it at the start of a "
        "conversation or when you need their city or language. It only ever returns the "
        "logged-in customer. Not for plan, contract or bill questions.",
        input_model=read.NoArgs,
        handler=read.get_customer,
    ),
    ToolSpec(
        name="get_current_plan",
        description="Get the customer's current plan (price, allowances, contract), the "
        "subscription start, contract end date, remaining_contract_months and the "
        "early_termination_fee_eur from the contracts policy (0 without a contract), plus any "
        "plan change already scheduled. Use it for questions about their own plan, contract "
        "or cancellation costs, and before suggesting a plan change. It never cancels "
        "anything: terminations go to a human via escalate_to_human.",
        input_model=read.NoArgs,
        handler=read.get_current_plan,
    ),
    ToolSpec(
        name="list_plans",
        description="List AdriaTel plans (price, data, minutes, SMS, EU roaming data, contract "
        "months, early termination fee per remaining month) and all add-ons such as the "
        "Balkan Roaming Pack in a separate addons list. Optionally only prepaid or postpaid. "
        "Use it to compare or recommend plans and add-ons. Not for the customer's own plan: "
        "use get_current_plan.",
        input_model=read.ListPlansArgs,
        handler=read.list_plans,
    ),
    ToolSpec(
        name="get_bill_breakdown",
        description="Get one of the customer's bills (latest if month is left out): total, due "
        "date, paid status, every line item, usual_amount_eur (average of up to three "
        "previous bills) and ratio_to_usual. Use it when the customer asks about a bill, a "
        "charge or why a bill is high. It returns facts only: decide eligibility for a "
        "goodwill credit from the billing policy, and never promise a refund or credit.",
        input_model=read.BillArgs,
        handler=read.get_bill_breakdown,
    ),
    ToolSpec(
        name="check_outage",
        description="Check the outage register for an active network outage in a city "
        "(default: the customer's city). Returns description, start and expected fix time, "
        "or active_outage null. Use it FIRST when the customer reports no signal, no mobile "
        "data or failed calls. If there is an active outage that is not past its expected fix "
        "time, do not open a ticket and do not escalate.",
        input_model=read.OutageArgs,
        handler=read.check_outage,
    ),
    ToolSpec(
        name="rag_search",
        description="Search the AdriaTel policy documents (billing, contracts, plans and prices, "
        "roaming, outages, SIM and eSIM) and return the most relevant sections. Use it for any "
        "question about policies, prices, rules or procedures, in English or Croatian, before "
        "answering. Not for the customer's own data: use get_current_plan or "
        "get_bill_breakdown for that. Base the answer only on the returned text and always "
        "cite the source of each section you use, e.g. (roaming-policy.md §2). If nothing "
        "relevant comes back, or low_confidence is true and no other tool supports an answer, "
        "do not guess: escalate_to_human with reason low_confidence.",
        input_model=rag_search.RagSearchArgs,
        handler=rag_search.rag_search,
    ),
    ToolSpec(
        name="change_plan",
        description="Upgrade the customer to a plan with a higher monthly price and no contract "
        "(e.g. Mobile 5 to Mobile 50), starting on the 1st of next month." + TWO_STEPS + " Not "
        "for downgrades, plans with a contract or cancellations: those return requires_human, "
        "then use escalate_to_human.",
        input_model=actions.ChangePlanArgs,
        handler=actions.change_plan,
        requires_confirmation=True,
    ),
    ToolSpec(
        name="reschedule_technician",
        description="Move the customer's EXISTING technician visit to another weekday, 1 to 14 "
        "days from today, morning or afternoon." + TWO_STEPS + " Never use it to book a new "
        "visit or promise one: only a human agent arranges visits. Returns no_appointment if "
        "the customer has no scheduled visit.",
        input_model=actions.RescheduleArgs,
        handler=actions.reschedule_technician,
        requires_confirmation=True,
    ),
    ToolSpec(
        name="open_ticket",
        description="Open a support ticket for a problem that needs follow-up, e.g. no mobile "
        "data with no known outage after the basic checks. Describe city, symptoms, when it "
        "started and steps tried (max 500 characters)." + TWO_STEPS + " Not when check_outage "
        "shows an active outage, and not instead of escalate_to_human for refunds, credits or "
        "terminations.",
        input_model=actions.TicketArgs,
        handler=actions.open_ticket,
        requires_confirmation=True,
    ),
    ToolSpec(
        name="escalate_to_human",
        description="Hand the conversation to a human agent. Use it for refund or credit "
        "requests, contract terminations, a frustrated customer, when you are not confident, "
        "when a problem has no known outage, or whenever a policy says a human must decide. "
        "Write a short summary for the human (max 800 characters). Always allowed, no "
        "confirmation needed. Calling it again in the same conversation returns the existing "
        "handoff instead of creating another.",
        input_model=escalation.EscalateArgs,
        handler=escalation.escalate_to_human,
    ),
]

TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


def anthropic_tool_definitions(for_agent: bool = False) -> list[dict]:
    """Ready for the `tools` parameter of the Anthropic Messages API.

    for_agent=True is what SophiAgent sends: action tools lose confirmation_token, because only
    the customer's Confirm button (SophiAgent.confirm_action) may run step 2.
    """
    definitions = []
    for tool in TOOLS:
        schema = tool.input_model.model_json_schema()
        description = tool.description
        if for_agent and tool.requires_confirmation:
            del schema["properties"]["confirmation_token"]
            description = description.replace(TWO_STEPS, AGENT_CONFIRMATION)
        definitions.append({"name": tool.name, "description": description, "input_schema": schema})
    return definitions


def execute_tool(name: str, raw_args: dict, ctx: ToolContext) -> dict:
    """Validate the LLM's arguments and run the tool. Always returns a dict, never raises."""
    tool = TOOLS_BY_NAME.get(name)
    if tool is None:
        return error("unknown_tool", f"There is no tool called '{name}'.")
    try:
        args = tool.input_model.model_validate(raw_args)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in exc.errors()
        )
        return error("invalid_arguments", f"Invalid arguments for {name}: {problems}")
    try:
        return tool.handler(ctx, args)
    except Exception:
        log.exception("Tool %s failed", name)
        ctx.session.rollback()  # never leave half of an action saved
        return error("internal_error", "Something went wrong on our side. Offer a human agent.")
