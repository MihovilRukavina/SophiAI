import re
from pathlib import Path

from fastapi.testclient import TestClient

from agent.agent import FIXED_TEXTS
from app.main import STATIC_DIR, app

client = TestClient(app)


def test_the_two_pages_are_html():
    chat = client.get("/")
    assert chat.status_code == 200 and chat.headers["content-type"].startswith("text/html")
    assert "Demo: pick a customer" in chat.text and "/static/js/chat.js" in chat.text
    console = client.get("/console")
    assert console.status_code == 200 and "/static/js/console.js" in console.text
    assert client.get("/static/css/app.css").status_code == 200


def test_no_script_writes_html_from_strings():
    """API text must go in with textContent; these would parse it as HTML (XSS)."""
    scripts = list(Path(STATIC_DIR, "js").glob("*.js"))
    assert len(scripts) == 2
    for script in scripts:
        source = re.sub(r"//.*", "", script.read_text())  # the comments may name them
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", source)


def test_the_chat_knows_the_handoff_notes():
    """chat.js shows these two notes as the handoff state, so it must know their exact text."""
    source = Path(STATIC_DIR, "js", "chat.js").read_text()
    for key in ("handed_off", "returned_to_ai"):
        for text in FIXED_TEXTS[key].values():
            assert f'"{text}"' in source
