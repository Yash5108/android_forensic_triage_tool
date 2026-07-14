from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse
import json
import os
from datetime import datetime
from typing import Optional
from app.orchestrator import run_triage
from pydantic import BaseModel

app = FastAPI(title="Forensic Triage API")

CASE_FOLDER_ROOT = os.path.join(os.path.dirname(__file__), "..", "case_folder")

class AcquireRequest(BaseModel):
    device_id: str
    targets: list[str] = ["calls", "sms", "contacts", "media"]
    attempt_whatsapp: bool = False
    whatsapp_mode: str = "both"


@app.post("/acquire")
def start_acquisition(request: AcquireRequest):
    try:
        case_id = run_triage(
            device_id=request.device_id,
            targets=request.targets,
            attempt_whatsapp=request.attempt_whatsapp,
            whatsapp_mode=request.whatsapp_mode,
        )
        return {"status": "success", "case_id": case_id}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "detail": str(e)})


def load_case_events(case_id: str) -> list[dict]:
    path = os.path.join(CASE_FOLDER_ROOT, case_id, "evidence.json")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f)


@app.get("/case/{case_id}/events")
def get_events(
    case_id: str,
    keyword: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
):
    events = load_case_events(case_id)

    if keyword:
        keyword_lower = keyword.lower()
        events = [
            e for e in events
            if keyword_lower in json.dumps(e["content_payload"]).lower()
        ]

    if date_from:
        events = [e for e in events if e["timestamp"] >= date_from]

    if date_to:
        events = [e for e in events if e["timestamp"] <= date_to]

    return JSONResponse(content=events)


@app.get("/case/{case_id}/audit-log")
def get_audit_log(case_id: str):
    path = os.path.join(CASE_FOLDER_ROOT, case_id, "audit_log.jsonl")
    if not os.path.exists(path):
        return JSONResponse(content=[])
    with open(path) as f:
        lines = [json.loads(line) for line in f if line.strip()]
    return JSONResponse(content=lines)


@app.get("/cases")
def list_cases():
    if not os.path.exists(CASE_FOLDER_ROOT):
        return []
    return sorted(os.listdir(CASE_FOLDER_ROOT))