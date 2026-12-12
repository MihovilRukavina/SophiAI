"""SophiAgent: the sophiAI tool-use loop on the plain Anthropic Messages API.

One turn runs from a customer message (or a Confirm/Cancel press) to sophiAI's reply:

1. Save the customer's message, load the whole history from the database.
2. Call the model with the system prompt, the tool definitions and the history.
3. If the reply has tool_use blocks, run each one through the registry with a ToolContext the
   backend builds (customer from the conversation, never from the model), save the
   tool_result blocks and go back to 2. Otherwise the reply text goes to the customer.

The prompt guides the model; this code guarantees the hard rules: the model never sees a
confirmation token, only confirm_action runs an action, the escalation backstops fire even
when the model forgets, and a handed-off conversation never calls the model.
"""

import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import anthropic
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from agent.prompt import build_system_prompt
from agent.trace import Tracer
from app.config import ANTHROPIC_MODEL, ANTHROPIC_TIMEOUT_S, PROMPT_VERSION
from app.models import ChatMessage, Conversation, Customer, Handoff, PendingAction
from tools.context import ToolContext, error
from tools.registry import TOOLS_BY_NAME, anthropic_tool_definitions, execute_tool

log = logging.getLogger(__name__)

MAX_MODEL_CALLS = 8  # per turn
MAX_TOOL_ERRORS = 3  # per turn
MAX_TOKENS = 16000  # a ceiling, not a target; thinking tokens count towards it

FIXED_TEXTS = {
    "handed_off": {
        "en": "A human agent will reply shortly.",
        "hr": "Naš djelatnik javit će vam se uskoro.",
    },
    "api_error": {
        "en": "Sorry, something went wrong on our side. Please try again in a moment.",
        "hr": "Oprostite, nešto je pošlo po krivu kod nas. Pokušajte ponovno za trenutak.",
    },
    "invalid_confirmation": {
        "en": "This confirmation is no longer valid, so nothing was changed.",
        "hr": "Ova potvrda više nije valjana pa ništa nije promijenjeno.",
    },
    "confirmed": {"en": "You confirmed the change.", "hr": "Potvrdili ste promjenu."},
    "cancelled": {
        "en": "You cancelled. Nothing was changed.",
        "hr": "Odustali ste. Ništa nije promijenjeno.",
    },
    "returned_to_ai": {
        "en": "sophiAI is back in the conversation.",
        "hr": "sophiAI je ponovno u razgovoru.",
    },
}

# Notes the backend writes into a conversation (role "system"). The model reads the whole note,
# which can hold a raw action result; customers only ever see the fixed text for its kind.
HANDOFF_NOTE = "[Handed off to a human agent.]"
RETURN_NOTE = "[A human agent handed the conversation back to sophiAI.]"
NOTE_KINDS = {
    "[Customer confirmed": "confirmed",
    "[Customer cancelled": "cancelled",
    HANDOFF_NOTE: "handed_off",
    RETURN_NOTE: "returned_to_ai",
}


def fixed_text(key: str, language: str) -> str:
    return FIXED_TEXTS[key].get(language, FIXED_TEXTS[key]["en"])


def public_note(note: str, language: str) -> str:
    """The customer's version of a backend note; an unknown note shows nothing."""
    kind = next((kind for prefix, kind in NOTE_KINDS.items() if note.startswith(prefix)), None)
    return fixed_text(kind, language) if kind else ""


def default_client() -> anthropic.Anthropic:
    """Reads ANTHROPIC_API_KEY from the environment (.env); our code never touches the key."""
    return anthropic.Anthropic(max_retries=2, timeout=ANTHROPIC_TIMEOUT_S)


@dataclass
class PendingConfirmation:
    token: str  # for the backend's Confirm button only, never shown to the model
    tool_name: str
    summary: str


@dataclass
class AgentReply:
    text: str
    status: Literal["answered", "awaiting_confirmation", "handed_off", "error"]
    conversation_id: str
    pending_action: PendingConfirmation | None = None


@dataclass
class Turn:
    """What the loop remembers during one turn."""

    session: Session
    conversation: Conversation
    language: str
    ctx: ToolContext
    tracer: Tracer
    trigger: str  # the customer's message or the Confirm/Cancel note
    texts: list[str] = field(default_factory=list)
    tool_errors: int = 0
    requires_human: str | None = None  # set when a tool says a human must decide
    escalated: bool = False
    pending: PendingConfirmation | None = None


def save_message(session: Session, conversation_id: str, role: str, content: list[dict]) -> None:
    session.add(
        ChatMessage(
            conversation_id=conversation_id,
            role=role,
            content_json=json.dumps(content, ensure_ascii=False),
            created_at=datetime.now(),
        )
    )
    session.commit()


def to_model_message(role: str, content: list[dict]) -> dict:
    """One stored message as the model sees it. The API only knows "user" and "assistant".

    A human agent spoke for AdriaTel, so their reply becomes assistant text marked
    "[Human agent]": after return_to_ai the model knows what the human said and promised, and
    that it was not sophiAI. Backend notes are user-side text, like the customer's messages.
    The API merges consecutive messages with the same role into one turn.
    """
    if role == "human_agent":
        text = "\n\n".join(block["text"] for block in content)
        return {"role": "assistant", "content": [{"type": "text", "text": f"[Human agent] {text}"}]}
    return {"role": "user" if role == "system" else role, "content": content}


def load_history(session: Session, conversation_id: str) -> list[dict]:
    rows = session.scalars(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation_id)
        .order_by(ChatMessage.id)
    )
    return [to_model_message(m.role, json.loads(m.content_json)) for m in rows]


def save_note(session: Session, conversation_id: str, note: str) -> None:
    save_message(session, conversation_id, "system", [{"type": "text", "text": note}])


def ms_since(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


class SophiAgent:
    def __init__(
        self,
        client,
        session_factory: sessionmaker,
        model: str = ANTHROPIC_MODEL,
        prompt_version: str = PROMPT_VERSION,
    ):
        self.client = client  # anthropic.Anthropic, or a fake in tests
        self.session_factory = session_factory
        self.model = model
        self.prompt_version = prompt_version
        self.tools = anthropic_tool_definitions(for_agent=True)

    # Called by the backend

    def start_conversation(self, customer_id: int) -> str:
        with self.session_factory() as session:
            conversation = Conversation(
                id=uuid.uuid4().hex, customer_id=customer_id, status="ai", created_at=datetime.now()
            )
            session.add(conversation)
            session.commit()
            return conversation.id

    def send_message(self, conversation_id: str, text: str) -> AgentReply:
        with self.session_factory() as session:
            conversation, customer = self._load(session, conversation_id)
            save_message(session, conversation_id, "user", [{"type": "text", "text": text}])
            if conversation.status != "ai":
                # A human owns the conversation now: store the message, never call the model.
                handed_off = fixed_text("handed_off", customer.language)
                return AgentReply(handed_off, "handed_off", conversation_id)
            return self._run_turn(session, conversation, customer, text)

    def confirm_action(self, conversation_id: str, token: str) -> AgentReply:
        """The customer pressed Confirm: run step 2 of the action, then let the model reply."""
        return self._answer_confirmation(conversation_id, token, confirmed=True)

    def cancel_action(self, conversation_id: str, token: str) -> AgentReply:
        return self._answer_confirmation(conversation_id, token, confirmed=False)

    def return_to_ai(self, conversation_id: str) -> None:
        """A human agent hands the conversation back to sophiAI (the console's Return to AI)."""
        with self.session_factory() as session:
            conversation, _ = self._load(session, conversation_id)
            conversation.status = "ai"
            save_note(session, conversation_id, RETURN_NOTE)
            # Close the waiting handoff, so a later escalation creates a new one.
            session.execute(
                update(Handoff)
                .where(Handoff.conversation_id == conversation_id, Handoff.status == "waiting")
                .values(status="resolved")
            )
            session.commit()

    # The loop

    def _run_turn(
        self,
        session: Session,
        conversation: Conversation,
        customer: Customer,
        trigger: str,
        tracer: Tracer | None = None,
    ) -> AgentReply:
        turn = Turn(
            session=session,
            conversation=conversation,
            language=customer.language,
            ctx=ToolContext(session, conversation.customer_id, conversation.id),
            tracer=tracer or Tracer(session, conversation.id, self.model, self.prompt_version),
            trigger=trigger,
        )
        system = build_system_prompt(customer, self.prompt_version)
        for _ in range(MAX_MODEL_CALLS):
            try:
                response = self._call_model(turn, system)
            except anthropic.APIError as exc:
                log.warning("Anthropic API call failed: %s: %s", type(exc).__name__, exc)
                turn.tracer.log("error", result=f"{type(exc).__name__}: {exc}")
                return AgentReply(fixed_text("api_error", turn.language), "error", conversation.id)

            blocks = [
                block.model_dump(mode="json", exclude_none=True) for block in response.content
            ]
            save_message(session, conversation.id, "assistant", blocks)
            turn.texts += [b.text for b in response.content if b.type == "text" and b.text.strip()]
            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if not tool_uses:
                return self._finish(turn)

            # Every tool_result goes back in ONE user message, in the order of the calls.
            results = [self._run_tool(turn, block) for block in tool_uses]
            save_message(session, conversation.id, "user", results)
            if turn.tool_errors >= MAX_TOOL_ERRORS:
                return self._finish(turn, gave_up=f"{turn.tool_errors} tool errors in one turn")
        return self._finish(turn, gave_up=f"no final answer after {MAX_MODEL_CALLS} model calls")

    def _call_model(self, turn: Turn, system: str):
        started = time.perf_counter()
        response = self.client.messages.create(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=system,
            tools=self.tools,
            messages=load_history(turn.session, turn.conversation.id),
        )
        turn.tracer.log(
            "llm_call",
            result=f"stop_reason={response.stop_reason}",
            latency_ms=ms_since(started),
            usage=response.usage,
        )
        return response

    def _run_tool(self, turn: Turn, block) -> dict:
        """Run one tool_use block and return its tool_result block."""
        spec = TOOLS_BY_NAME.get(block.name)
        is_action = spec is not None and spec.requires_confirmation
        started = time.perf_counter()
        if is_action and "confirmation_token" in block.input:
            # Only confirm_action (the customer's button) may run step 2, never the model.
            result = error(
                "confirmation_not_allowed",
                "Only the customer can confirm, with the Confirm button. Call the tool without "
                "confirmation_token.",
            )
        elif is_action and turn.pending:
            result = error(
                "one_action_at_a_time",
                "The customer already has an action to confirm. Wait for their answer first.",
            )
        else:
            result = execute_tool(block.name, block.input, turn.ctx)

        if result.get("status") == "confirmation_required":
            token, summary = result["confirmation_token"], result["summary"]
            turn.pending = PendingConfirmation(token, block.name, summary)
            # The model gets the summary but never the token.
            result = {
                "ok": True,
                "status": "confirmation_required",
                "summary": summary,
                "message": "The customer has been asked to confirm with a button. "
                "Nothing has changed yet.",
            }
        elif not result["ok"]:
            turn.tool_errors += 1
            if result["error_code"] == "requires_human":
                turn.requires_human = f"{block.name} returned requires_human: {result['message']}"
        elif block.name == "escalate_to_human":
            turn.escalated = True

        turn.tracer.log(
            "tool_call",
            tool_name=block.name,
            args=block.input,
            result=result,
            latency_ms=ms_since(started),
        )
        return {
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": json.dumps(result, ensure_ascii=False),  # JSON only: results are data
            "is_error": not result["ok"],
        }

    def _finish(self, turn: Turn, gave_up: str | None = None) -> AgentReply:
        """Apply the deterministic escalation backstops, then build the reply."""
        if gave_up:
            turn.tracer.log("error", result=gave_up)
        problem = gave_up or turn.requires_human
        forced = problem is not None and not turn.escalated
        if forced:
            self._escalate(turn, "low_confidence" if gave_up else "other", problem)

        text = "\n\n".join(turn.texts)
        conversation_id = turn.conversation.id
        if turn.escalated:
            turn.conversation.status = "human"
            save_note(turn.session, conversation_id, HANDOFF_NOTE)  # commits the status too
            if forced or not text:
                text = f"{text}\n\n{fixed_text('handed_off', turn.language)}".strip()
            return AgentReply(text, "handed_off", conversation_id)
        if not text:  # e.g. stop_reason "refusal" with no text
            turn.tracer.log("error", result="the model returned no text")
            return AgentReply(fixed_text("api_error", turn.language), "error", conversation_id)
        if turn.pending:
            return AgentReply(text, "awaiting_confirmation", conversation_id, turn.pending)
        return AgentReply(text, "answered", conversation_id)

    def _escalate(self, turn: Turn, reason: str, cause: str) -> None:
        """Escalate in code, with a summary in the same 4 parts the prompt asks for."""
        summary = (
            f"Issue: {turn.trigger[:300]}\n"
            f"Cause found: {cause[:300]}\n"
            "Customer wants: see the conversation\n"
            "Relevant policy: none checked (automatic escalation by sophiAI's code)"
        )
        args = {"reason": reason, "summary": summary}
        result = execute_tool("escalate_to_human", args, turn.ctx)
        turn.tracer.log("escalation", tool_name="escalate_to_human", args=args, result=result)
        turn.escalated = result["ok"]

    # Confirm / Cancel

    def _answer_confirmation(self, conversation_id: str, token: str, confirmed: bool) -> AgentReply:
        with self.session_factory() as session:
            conversation, customer = self._load(session, conversation_id)
            if conversation.status != "ai":
                handed_off = fixed_text("handed_off", customer.language)
                return AgentReply(handed_off, "handed_off", conversation_id)
            tracer = Tracer(session, conversation_id, self.model, self.prompt_version)
            action = session.scalars(
                select(PendingAction).where(PendingAction.token == token)
            ).first()
            # Refused before anything runs or the model is called: unknown, used, or from
            # another conversation (which includes every other customer's).
            if action is None or action.used or action.conversation_id != conversation_id:
                tracer.log("confirmation", result="refused: unknown, used or foreign token")
                invalid = fixed_text("invalid_confirmation", customer.language)
                return AgentReply(invalid, "error", conversation_id)

            args = json.loads(action.args_json)
            if confirmed:
                ctx = ToolContext(session, conversation.customer_id, conversation_id)
                # Step 2 through the registry: two_step() checks the token once more.
                result = execute_tool(action.tool_name, {**args, "confirmation_token": token}, ctx)
                note = f"[Customer confirmed. Result: {json.dumps(result, ensure_ascii=False)}]"
            else:
                claimed = session.execute(
                    update(PendingAction)
                    .where(PendingAction.id == action.id, PendingAction.used.is_(False))
                    .values(used=True)
                ).rowcount
                session.commit()
                if not claimed:  # confirmed a moment ago, e.g. a double click
                    invalid = fixed_text("invalid_confirmation", customer.language)
                    return AgentReply(invalid, "error", conversation_id)
                result, note = "cancelled", "[Customer cancelled. Nothing was changed.]"
            tracer.log("confirmation", tool_name=action.tool_name, args=args, result=result)
            save_note(session, conversation_id, note)
            return self._run_turn(session, conversation, customer, note, tracer)

    def _load(self, session: Session, conversation_id: str) -> tuple[Conversation, Customer]:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None:
            raise ValueError(f"Unknown conversation {conversation_id}")
        return conversation, session.get(Customer, conversation.customer_id)
