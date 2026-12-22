"""FastAPI Application Entrypoint for ResearchMate."""

from __future__ import annotations

import json
import logging
import threading
import time
from contextlib import asynccontextmanager
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

logger = logging.getLogger("researchmate.api")
_HEALTH_CACHE: dict[str, Any] = {"ts": 0.0, "paper_count": 0, "topic_count": 0}
_HEALTH_CACHE_TTL_SEC = 60.0

from .analytics_service import get_chat_suggestions, get_dashboard_overview, get_filter_options, get_topic_detail
from .config import (
    CORS_ORIGINS,
    GEMINI_API_KEY,
    GEMINI_CHAT_MODEL,
    GEMINI_FAST_MODEL,
    GOOGLE_SERVICE_ACCOUNT_JSON,
    GOOGLE_SHEET_CLEAN_TAB,
    GOOGLE_SHEET_QUARANTINE_TAB,
    GOOGLE_SHEET_RAW_TAB,
    GOOGLE_SPREADSHEET_ID,
    SBERT_MODEL_NAME,
    get_topic_display_name,
    has_google_service_account,
)
from .database import get_db, get_setting, init_db, serialize_paper_row, set_setting
from .rag_service import stream_rag_chat
from .sync_pipeline import execute_incremental_sync, get_sync_live_state
from .vector_store import vector_store

scheduler = BackgroundScheduler(timezone="Asia/Jakarta")
SYNC_JOB_ID = "researchmate_incremental_sync"


def _configure_scheduler_job() -> dict[str, Any]:
    enabled = get_setting("scheduler_enabled", "false").lower() == "true"
    day_of_week = get_setting("cron_day_of_week", "sun")
    hour = int(get_setting("cron_hour", "2") or 2)
    minute = int(get_setting("cron_minute", "0") or 0)
    batch_limit = int(get_setting("batch_limit", "30") or 30)

    if scheduler.get_job(SYNC_JOB_ID):
        scheduler.remove_job(SYNC_JOB_ID)

    if enabled:
        trigger = CronTrigger(day_of_week=day_of_week, hour=hour, minute=minute, timezone="Asia/Jakarta")
        scheduler.add_job(
            execute_incremental_sync,
            trigger=trigger,
            kwargs={"batch_limit": batch_limit, "trigger_type": "scheduled_cron"},
            id=SYNC_JOB_ID,
            replace_existing=True,
        )

    job = scheduler.get_job(SYNC_JOB_ID)
    return {
        "enabled": enabled,
        "day_of_week": day_of_week,
        "hour": hour,
        "minute": minute,
        "batch_limit": batch_limit,
        "next_run_time": job.next_run_time.isoformat() if (job and job.next_run_time) else None,
    }


def _warmup_sbert_background() -> None:
    try:
        get_dashboard_overview(force_refresh=True)
    except Exception:
        pass
    try:
        vector_store.get_encoder()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    vector_store.load_index()
    if not scheduler.running:
        scheduler.start()
    _configure_scheduler_job()
    # Warm up SBERT encoder in background so server starts immediately
    threading.Thread(target=_warmup_sbert_background, daemon=True).start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="ResearchMate API",
    description="AI-Powered Scientific Literature Exploration, Topic Intelligence & Grounded Gemini RAG Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=86400,
)


@app.middleware("http")
async def timing_header_middleware(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.1f}"
    if elapsed_ms >= 2000.0:
        logger.warning(
            "slow_request method=%s path=%s status=%d elapsed_ms=%.1f",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
    return response


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=2, max_length=3000)
    mode: str = Field(default="qa", pattern="^(qa|idea|compare)$")
    session_id: str | None = None
    client_id: str | None = None
    topic_id: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    work_type: str | None = None
    pinned_paper_ids: list[str] = Field(default_factory=list)
    top_k: int = Field(default=7, ge=2, le=12)


def _resolve_client_id(header_val: str | None, body_val: str | None = None) -> str:
    raw = (header_val or body_val or "").strip()
    return raw[:80]


class SyncRunRequest(BaseModel):
    from_date: str | None = None
    batch_limit: int = Field(default=20, ge=1, le=100)


class SchedulerUpdateRequest(BaseModel):
    enabled: bool
    day_of_week: str = Field(default="sun", pattern="^(mon|tue|wed|thu|fri|sat|sun|\\*)$")
    hour: int = Field(default=2, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    batch_limit: int = Field(default=30, ge=5, le=100)


@app.get("/api/health")
def health_check(deep: bool = Query(default=False, description="Force live SQLite and ChromaDB count checks")) -> dict[str, Any]:
    now = time.monotonic()
    if deep or _HEALTH_CACHE["paper_count"] == 0 or (now - _HEALTH_CACHE["ts"]) >= _HEALTH_CACHE_TTL_SEC:
        with get_db() as conn:
            paper_count = int(conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0])
            topic_count = int(conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0])
        _HEALTH_CACHE["paper_count"] = paper_count
        _HEALTH_CACHE["topic_count"] = topic_count
        _HEALTH_CACHE["ts"] = now
    else:
        paper_count = int(_HEALTH_CACHE["paper_count"])
        topic_count = int(_HEALTH_CACHE["topic_count"])

    job = scheduler.get_job(SYNC_JOB_ID)
    chroma_count = vector_store.get_chroma_count(force_refresh=deep)
    return {
        "status": "ok",
        "papers_count": paper_count,
        "topics_count": topic_count,
        "vector_backend": vector_store.get_backend_name(),
        "vector_index_ready": vector_store.is_ready(),
        "chroma_count": chroma_count,
        "vector_count": chroma_count if chroma_count > 0 else (len(vector_store.vectors) if vector_store.vectors is not None else 0),
        "sbert_loaded": vector_store._sbert_model is not None,
        "sbert_model": SBERT_MODEL_NAME,
        "gemini_configured": bool(GEMINI_API_KEY),
        "gemini_chat_model": GEMINI_CHAT_MODEL,
        "gemini_fast_model": GEMINI_FAST_MODEL,
        "google_sheets_connected": has_google_service_account(),
        "scheduler_next_run": job.next_run_time.isoformat() if (job and job.next_run_time) else None,
    }


@app.get("/api/dashboard")
def api_dashboard() -> dict[str, Any]:
    return get_dashboard_overview()


@app.get("/api/filters")
def api_filters() -> dict[str, Any]:
    return get_filter_options()


@app.get("/api/topics")
def api_topics() -> list[dict[str, Any]]:
    data = get_dashboard_overview()
    return data["all_topics_summary"]


@app.get("/api/topics/{topic_id}")
def api_topic_detail(topic_id: int) -> dict[str, Any]:
    detail = get_topic_detail(topic_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"Topik T{topic_id} tidak ditemukan.")
    return detail


@app.get("/api/papers/search")
def api_search_papers(
    q: str = Query(default="", description="Semantic or keyword query"),
    topic_id: int | None = Query(default=None),
    year_min: int | None = Query(default=None),
    year_max: int | None = Query(default=None),
    subfield: str | None = Query(default=None),
    work_type: str | None = Query(default=None),
    sort_by: str = Query(default="hybrid", pattern="^(hybrid|relevance|citations|newest|oldest)$"),
    limit: int = Query(default=18, ge=1, le=60),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return vector_store.search_papers(
        query=q,
        top_k=limit,
        offset=offset,
        topic_id=topic_id,
        year_min=year_min,
        year_max=year_max,
        subfield=subfield,
        work_type=work_type,
        sort_by=sort_by,
        translate_if_indonesian=True,
    )


@app.get("/api/papers/detail")
def api_paper_detail(openalex_id: str = Query(...)) -> dict[str, Any]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM papers WHERE openalex_id = ?", (openalex_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Publikasi tidak ditemukan.")

    paper = serialize_paper_row(row)
    paper["topic_display_name"] = vector_store.resolve_topic_name(paper["topic_id"], paper["topic_label"])

    # Compute top 5 semantically nearest related papers directly via ChromaDB (with NumPy fallback)
    related = vector_store.find_related_papers(
        openalex_id=paper["openalex_id"],
        vector_idx=paper.get("vector_idx"),
        top_k=5,
    )

    return {"paper": paper, "related_papers": related}


@app.post("/api/chat/stream")
def api_chat_stream(
    req: ChatRequest,
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> StreamingResponse:
    cid = _resolve_client_id(x_client_id, req.client_id)
    generator = stream_rag_chat(
        message=req.message,
        mode=req.mode,
        session_id=req.session_id,
        client_id=cid,
        topic_id=req.topic_id,
        year_min=req.year_min,
        year_max=req.year_max,
        work_type=req.work_type,
        pinned_paper_ids=req.pinned_paper_ids,
        top_k=req.top_k,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/chat/suggestions")
def api_chat_suggestions(
    topic_id: int | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> list[dict[str, Any]]:
    cid = _resolve_client_id(x_client_id)
    return get_chat_suggestions(client_id=cid, topic_id=topic_id)


@app.get("/api/chat/sessions")
def api_list_chat_sessions(
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> list[dict[str, Any]]:
    cid = _resolve_client_id(x_client_id)
    if not cid:
        return []
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT session_id, title, mode, created_at, updated_at
            FROM chat_sessions
            WHERE client_id = ?
            ORDER BY updated_at DESC
            LIMIT 30
            """,
            (cid,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/chat/sessions/{session_id}")
def api_get_chat_session(
    session_id: str,
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> dict[str, Any]:
    cid = _resolve_client_id(x_client_id)
    if not cid:
        raise HTTPException(status_code=404, detail="Sesi chat tidak ditemukan.")
    with get_db() as conn:
        sess = conn.execute(
            "SELECT * FROM chat_sessions WHERE session_id = ? AND client_id = ?",
            (session_id, cid),
        ).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail="Sesi chat tidak ditemukan.")
        msgs = conn.execute(
            "SELECT id, role, content, rewritten_query, citations_json, created_at FROM chat_messages WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
    return {
        "session": dict(sess),
        "messages": [
            {
                "id": m["id"],
                "role": m["role"],
                "content": m["content"],
                "rewritten_query": m["rewritten_query"],
                "citations": json.loads(m["citations_json"] or "[]"),
                "created_at": m["created_at"],
            }
            for m in msgs
        ],
    }


@app.delete("/api/chat/sessions/{session_id}")
def api_delete_chat_session(
    session_id: str,
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> dict[str, str]:
    cid = _resolve_client_id(x_client_id)
    if not cid:
        raise HTTPException(status_code=404, detail="Sesi chat tidak ditemukan.")
    with get_db() as conn:
        conn.execute(
            "DELETE FROM chat_sessions WHERE session_id = ? AND client_id = ?",
            (session_id, cid),
        )
        conn.commit()
    return {"status": "deleted", "session_id": session_id}


@app.get("/api/sync/status")
def api_sync_status() -> dict[str, Any]:
    with get_db() as conn:
        runs = conn.execute("SELECT * FROM sync_runs ORDER BY started_at DESC LIMIT 15").fetchall()
        quarantine = conn.execute("SELECT * FROM quarantine_papers ORDER BY id DESC LIMIT 30").fetchall()
        total_papers = int(conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0])
        dynamic_count = int(
            conn.execute("SELECT COUNT(*) FROM papers WHERE source_origin != 'bootstrap'").fetchone()[0]
        )
        quarantine_count = int(conn.execute("SELECT COUNT(*) FROM quarantine_papers").fetchone()[0])

    job = scheduler.get_job(SYNC_JOB_ID)
    return {
        "live": get_sync_live_state(),
        "stats": {
            "total_papers": total_papers,
            "bootstrap_papers": total_papers - dynamic_count,
            "dynamic_synced_papers": dynamic_count,
            "quarantine_count": quarantine_count,
            "last_sync_from_date": get_setting("last_sync_from_date", "2026-11-01"),
        },
        "google_sheets": {
            "spreadsheet_id": GOOGLE_SPREADSHEET_ID,
            "raw_tab": GOOGLE_SHEET_RAW_TAB,
            "clean_tab": GOOGLE_SHEET_CLEAN_TAB,
            "quarantine_tab": GOOGLE_SHEET_QUARANTINE_TAB,
            "service_account_configured": GOOGLE_SERVICE_ACCOUNT_JSON.exists(),
            "service_account_path": str(GOOGLE_SERVICE_ACCOUNT_JSON),
        },
        "scheduler": {
            "enabled": get_setting("scheduler_enabled", "false").lower() == "true",
            "day_of_week": get_setting("cron_day_of_week", "sun"),
            "hour": int(get_setting("cron_hour", "2") or 2),
            "minute": int(get_setting("cron_minute", "0") or 0),
            "batch_limit": int(get_setting("batch_limit", "30") or 30),
            "next_run_time": job.next_run_time.isoformat() if (job and job.next_run_time) else None,
        },
        "recent_runs": [dict(r) for r in runs],
        "quarantine_samples": [dict(q) for q in quarantine],
    }


@app.post("/api/sync/run")
def api_sync_run(req: SyncRunRequest) -> dict[str, Any]:
    live = get_sync_live_state()
    if live["running"]:
        return {"status": "already_running", "live": live}

    def _bg():
        execute_incremental_sync(from_date=req.from_date, batch_limit=req.batch_limit, trigger_type="manual_ui")

    threading.Thread(target=_bg, daemon=True).start()
    return {"status": "started", "message": "Sinkronisasi inkremental dimulai di latar belakang."}


@app.put("/api/sync/scheduler")
def api_update_scheduler(req: SchedulerUpdateRequest) -> dict[str, Any]:
    set_setting("scheduler_enabled", "true" if req.enabled else "false")
    set_setting("cron_day_of_week", req.day_of_week)
    set_setting("cron_hour", str(req.hour))
    set_setting("cron_minute", str(req.minute))
    set_setting("batch_limit", str(req.batch_limit))
    config = _configure_scheduler_job()
    return {"status": "updated", "scheduler": config}
