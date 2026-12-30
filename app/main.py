"""FastAPI app: chat endpoint, receipts viewer, health, single-page UI."""
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .agent import (Agent, FALLBACK_REASON_FORCED, FALLBACK_REASON_UNREACHABLE)
from .config import load_settings
from .fixtures import Store
from .model import ModelClient
from .receipts import ReceiptLog
from .tools import Tools

STATIC = Path(__file__).resolve().parent / "static"

MAX_MESSAGES_PER_TURN = 50
MAX_CONTENT_CHARS = 10_000
ALLOWED_ROLES = {"user", "assistant"}


def create_app(receipts_path: str | None = None,
               deterministic: bool = False) -> FastAPI:
    settings = load_settings()
    store = Store()
    log = ReceiptLog(receipts_path or settings.receipts_path)
    model = None if (deterministic or settings.deterministic_only) \
        else ModelClient(settings)
    fallback_reason = (FALLBACK_REASON_FORCED if settings.deterministic_only
                       else FALLBACK_REASON_UNREACHABLE)
    agent = Agent(store, Tools(store, log,
                               planted_tamper=store.planted_tamper,
                               planted_key=store.planted_tamper_key),
                  model=model, fallback_reason=fallback_reason)

    app = FastAPI(title="synthetic-assistant",
                  description="The shape of a governed assistant, with "
                              "invented insides.")
    app.state.agent = agent
    app.state.log = log
    app.state.store = store
    app.state.settings = settings

    class ChatIn(BaseModel):
        messages: list[dict] = Field(min_length=1, max_length=MAX_MESSAGES_PER_TURN)

    def _validated_messages(messages: list[dict]) -> list[dict]:
        """Only user/assistant turns with string content reach the agent.
        Client-supplied system/tool messages and malformed shapes are
        rejected before they can touch the model transcript."""
        out = []
        for m in messages:
            role, content = m.get("role"), m.get("content")
            if role not in ALLOWED_ROLES or not isinstance(content, str):
                raise HTTPException(
                    status_code=422,
                    detail="messages must be {role: user|assistant, "
                           "content: string}")
            out.append({"role": role,
                        "content": content[:MAX_CONTENT_CHARS]})
        return out

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "synthetic": True,
            "model": "deterministic-fallback" if model is None
                     else settings.model_name,
        }

    @app.post("/chat")
    def chat(body: ChatIn, request: Request):
        try:
            result = request.app.state.agent.turn(
                _validated_messages(body.messages))
        except HTTPException:
            raise
        except Exception as e:  # never leak internals to the UI
            return JSONResponse(status_code=500,
                                content={"error": f"turn failed: {type(e).__name__}"})
        return result

    @app.get("/receipts")
    def receipts(request: Request):
        from .receipts import verify_receipts
        log = request.app.state.log
        valid, problems = log.verify()
        planted = request.app.state.store.planted_tamper
        p_valid, p_problems = verify_receipts(
            planted, request.app.state.store.planted_tamper_key)
        return {
            "receipts": log.read(),
            "chain_valid": valid,
            "problems": problems,
            "planted_tamper": {
                "description": "A real chain with row 2 edited after "
                               "signing. Detection is the demo.",
                "chain_valid": p_valid,
                "problems": p_problems,
                "rows": planted,
            },
            "synthetic": True,
        }

    @app.get("/", response_class=HTMLResponse)
    def index():
        return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8"))

    return app


app = create_app()
