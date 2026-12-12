"""A fake Anthropic client for the sophiAI agent tests: scripted replies, no network, no key.

The responses are real anthropic.types objects, so the agent runs exactly the code it runs
against the real API.
"""

import copy
import json
from itertools import count

from anthropic.types import Message, TextBlock, ToolUseBlock, Usage

USAGE = Usage(input_tokens=1000, output_tokens=50)
_ids = count(1)


class FakeLLM:
    """Stands in for anthropic.Anthropic: returns (or raises) the scripted responses in order
    and records every request, so tests can check exactly what the model was sent."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.messages = self  # the agent calls client.messages.create(...)

    def create(self, **request):
        self.requests.append(copy.deepcopy(request))
        assert self.responses, "the agent called the model more often than the test scripted"
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def message(*content, stop_reason: str) -> Message:
    return Message(
        id=f"msg_{next(_ids)}",
        type="message",
        role="assistant",
        model="fake",
        content=list(content),
        stop_reason=stop_reason,
        stop_sequence=None,
        usage=USAGE,
    )


def reply(text: str) -> Message:
    return message(TextBlock(type="text", text=text), stop_reason="end_turn")


def tool_call(name: str, **args) -> Message:
    block = ToolUseBlock(type="tool_use", id=f"toolu_{next(_ids)}", name=name, input=args)
    return message(block, stop_reason="tool_use")


def tool_results(request: dict) -> list[tuple[dict, bool]]:
    """(parsed result, is_error) for each tool_result in the last message of a request."""
    return [(json.loads(b["content"]), b["is_error"]) for b in request["messages"][-1]["content"]]
