"""Browser call simulator over WebSocket, using typed replies (no microphone or STT in CI)."""
from fastapi.testclient import TestClient

from app import db
from app.main import app


def _drain(ws, until):
    seen = []
    while True:
        m = ws.receive_json()
        seen.append(m)
        if m["type"] in until:
            return seen


def test_simulator_call_with_typed_replies():
    with TestClient(app) as client, client.websocket_connect("/ws/simulator") as ws:
        ws.send_json({"type": "start", "staff_id": "FS010", "language": "hi"})
        first = _drain(ws, {"listening"})
        call = first[0]
        assert call["type"] == "call" and call["stt"] is False
        greet = next(m for m in first if m["type"] == "agent")
        assert greet["lang"] == "hi" and "automated call" in greet["text_en"] and greet["audio"] is None
        ws.send_json({"type": "text", "text": "मैं सफ़र में हूँ, बस लेट हो गई।"})
        msgs = _drain(ws, {"listening", "outcome"})
        assert any(m["type"] == "transcript" for m in msgs)
        assert any(m["type"] == "agent" and m["kind"] == "ask_time" for m in msgs)
        ws.send_json({"type": "text", "text": "लगभग 1 बजे।"})
        msgs = _drain(ws, {"outcome"})
        out = msgs[-1]
        assert out["status"] == "done"
        assert out["outcome"]["reason"] == "travelling" and out["outcome"]["expected_checkin"] == "13:00"
    with db.session_scope() as s:
        c = s.get(db.Call, call["call_id"])
        assert c.source == "simulator" and c.dedupe_key is None and len(c.turns) == 5


def test_simulator_no_answer():
    with TestClient(app) as client, client.websocket_connect("/ws/simulator") as ws:
        ws.send_json({"type": "start", "staff_id": "FS011", "answer": "no_answer"})
        msgs = _drain(ws, {"outcome"})
        assert msgs[-1]["status"] == "no_answer"
