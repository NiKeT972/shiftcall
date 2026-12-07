"""Exercise the synthetic run and its artifacts through the demo API."""
import asyncio
import json
from io import BytesIO

from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook

from app import runs
from app.main import app


async def test_demo_run_replay_retry_and_manager_alert(clean_today):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        roster = (await client.get("/api/roster/today")).json()
        assert roster["on_leave"] and roster["counts"]["checked_in"]

        async def run_demo():
            run_id = (await client.post("/api/runs", json={})).json()["run_id"]
            await asyncio.wait_for(runs.wait(run_id), timeout=60)
            return run_id

        run_id = await run_demo()
        stream_url = f"/api/runs/{run_id}/events"
        replay = await asyncio.wait_for(client.get(stream_url), timeout=5)
        events = [json.loads(line[6:]) for line in replay.text.splitlines() if line.startswith("data: ")]
        assert events[-1]["status"] == "completed"
        after_end = await asyncio.wait_for(client.get(stream_url, params={"since": events[-1]["seq"] + 1}), timeout=5)
        assert after_end.text == ""

        calls = (await client.get("/api/calls", params={"run_id": run_id})).json()
        first_attempts = {call["staff_id"]: call for call in calls if call["attempt"] == 1}
        assert set(first_attempts) == {entry["staff_id"] for entry in roster["to_call"]}
        assert set(first_attempts).isdisjoint(roster["on_leave"] + roster["weekly_off"])
        retries = {call["staff_id"]: call for call in calls if call["attempt"] == 2}
        assert retries.keys() == {sid for sid, call in first_attempts.items()
                                  if call["status"] in ("no_answer", "voicemail")}

        escalations = (await client.get("/api/escalations", params={"day": roster["day"]})).json()
        unreachable = [item for item in escalations if item["rule_id"] == "unreachable"]
        assert unreachable
        managers = (await client.get("/api/managers")).json()
        outbox = (await client.get("/api/outbox")).json()
        for item in unreachable:
            staff = (await client.get(f"/api/staff/{item['staff_id']}")).json()
            assert item["call_id"] == retries[staff["id"]]["id"]
            assert item["owner_role"] == "BM" and item["owner"] == staff["bm"]
            manager = next(m for m in managers if m["role"] == "BM" and m["name"] == staff["bm"])
            mail = next(m for m in outbox if m["kind"] == "alert" and m["to"] == manager["email"])
            assert mail["status"] == "captured"
            body = (await client.get(f"/api/outbox/{mail['id']}/html")).text
            assert item["title"] in body and staff["name"] in body

        repeat_id = await run_demo()
        assert (await client.get("/api/calls", params={"run_id": repeat_id})).json() == []
        assert (await client.get("/api/outbox")).json() == outbox


async def test_report_downloads_and_manager_scope():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        managers = (await client.get("/api/managers")).json()
        for kind, role, staff_count in (("daily", "BM", 15), ("weekly", "ZM", 45), ("monthly", "HR", 90)):
            manager = next(m for m in managers if m["role"] == role)
            result = await client.post("/api/reports/build", params={"kind": kind, "manager_id": manager["id"]})
            assert result.status_code == 200
            report = result.json()
            assert report["kpis"]["staff"] == staff_count
            xlsx, pdf = [await client.get(f"/api/reports/files/{name}") for name in report["files"]]
            assert xlsx.status_code == pdf.status_code == 200
            assert pdf.content.startswith(b"%PDF")
            workbook = load_workbook(BytesIO(xlsx.content), read_only=True)
            assert {"Summary", "By branch", "Trend"} <= set(workbook.sheetnames)
            workbook.close()

        hr = next(m for m in managers if m["role"] == "HR")
        for invalid_id in (0, hr["id"]):
            response = await client.post("/api/reports/build", params={"kind": "daily", "manager_id": invalid_id})
            assert response.status_code == 404
