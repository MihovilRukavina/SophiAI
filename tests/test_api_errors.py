import anthropic
import httpx2
from fake_llm import reply


def start(client) -> str:
    response = client.post("/api/conversations", json={"account_number": "HR-48213"})
    return response.json()["conversation_id"]


def test_an_exception_inside_the_agent_returns_short_json(api):
    client, llm = api
    llm.responses.append(RuntimeError("database password is hunter2"))
    response = client.post(f"/api/conversations/{start(client)}/messages", json={"text": "Hi"})

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "hunter2" not in response.text and "Traceback" not in response.text


def test_an_api_failure_is_an_agent_reply_with_status_error(api):
    client, llm = api
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    llm.responses += [anthropic.APIConnectionError(request=request), reply("Hi again!")]
    conv = start(client)

    failed = client.post(f"/api/conversations/{conv}/messages", json={"text": "Hi"})
    assert failed.status_code == 200 and failed.json()["status"] == "error"
    assert failed.json()["text"].startswith("Sorry, something went wrong")
    again = client.post(f"/api/conversations/{conv}/messages", json={"text": "Hi?"})
    assert again.json()["status"] == "answered"


def test_health_still_works(api):
    client, _ = api
    assert client.get("/health").json() == {"status": "ok"}
