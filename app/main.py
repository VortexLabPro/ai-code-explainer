from pathlib import Path
import os
import time
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
import json
import asyncio
from fastapi.staticfiles import StaticFiles

from .models import ExplainRequest, ExplainResponse
from .services.explainer import CodeExplainer


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="AI Code Explainer",
    description="Beginner-friendly code explanations with error detection and improvement tips.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

explainer = CodeExplainer()

# Simple in-memory per-IP rate limiter (not suitable for multi-worker production)
RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MIN", "60"))
RATE_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))
API_KEY = os.getenv("API_KEY", "")
_RATE_MAP: dict[str, deque] = defaultdict(lambda: deque())


def authorize_request(request: Request) -> None:
    # optional API key protection
    if API_KEY:
        key = request.headers.get("x-api-key") or request.headers.get("X-Api-Key")
        if not key or key != API_KEY:
            raise HTTPException(status_code=401, detail="Unauthorized")

    # rate limiting by IP
    try:
        ip = request.client.host if request.client else "unknown"
    except Exception:
        ip = "unknown"
    now = time.time()
    dq = _RATE_MAP[ip]
    # prune
    while dq and dq[0] <= now - RATE_WINDOW:
        dq.popleft()
    if len(dq) >= RATE_LIMIT:
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded ({RATE_LIMIT}/{RATE_WINDOW}s)")
    dq.append(now)


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/explain", response_model=ExplainResponse, dependencies=[Depends(authorize_request)])
async def explain_code(payload: ExplainRequest) -> ExplainResponse:
    code = payload.code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="Please paste some code first.")

    return await explainer.explain(
        code=code,
        language=payload.language,
        mode=payload.mode,
        eli10=payload.eli10,
    )


@app.post("/api/explain_local", response_model=ExplainResponse, dependencies=[Depends(authorize_request)])
def explain_local(payload: ExplainRequest) -> ExplainResponse:
    code = payload.code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="Please paste some code first.")

    # Run the fast local explanation synchronously to provide immediate feedback
    explanation = explainer._explain_locally(
        code=code,
        language=payload.language or None,
        mode=payload.mode,
        eli10=payload.eli10,
    )
    return ExplainResponse(language=payload.language or explainer.detect_language(code, payload.language), explanation=explanation, source="local", notes=[])


@app.post("/api/explain_stream", dependencies=[Depends(authorize_request)])
async def explain_stream(payload: ExplainRequest):
    code = payload.code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="Please paste some code first.")

    async def event_generator():
        # quick local explanation first
        try:
            local_explanation = explainer._explain_locally(
                code=code,
                language=payload.language or explainer.detect_language(code, payload.language),
                mode=payload.mode,
                eli10=payload.eli10,
            )
            yield f"event: chunk\ndata: {json.dumps({'stage':'local','explanation': local_explanation}, ensure_ascii=False)}\n\n"
        except Exception:
            # ignore local errors and continue
            yield f"event: chunk\ndata: {json.dumps({'stage':'local','explanation': ''})}\n\n"

        # now produce full explanation (may use AI) and yield final
        try:
            final = await explainer.explain(
                code=code,
                language=payload.language,
                mode=payload.mode,
                eli10=payload.eli10,
            )
            payload_obj = {
                'stage': 'final',
                'language': final.language,
                'explanation': final.explanation,
                'source': final.source,
                'notes': final.notes,
            }
            yield f"event: final\ndata: {json.dumps(payload_obj, ensure_ascii=False)}\n\n"
        except Exception as exc:
            err = {'stage': 'error', 'detail': str(exc)}
            yield f"event: error\ndata: {json.dumps(err)}\n\n"

    return StreamingResponse(event_generator(), media_type='text/event-stream')
