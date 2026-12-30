"""FastAPI app: chat endpoint, receipts viewer, health, single-page UI."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .agent import Agent
from .config import load_settings
from .fixtures import Store
from .model import ModelClient
from .receipts import ReceiptLog
from .tools import Tools

STATIC = Path(__file__).resolve().parent / "static"


def create_app(receipts_path: str | None = None,
               deterministic: bool = False) -> FastAPI:
    settings = load_settings()
    store = Store()
    log = ReceiptLog(receipts_path or settings.receipts_path)
    model = None if (deterministic or settings.deterministic_only) \
        else ModelClient(settings)
    agent = Agent(store, Tools(store, log), model=model)

    app = FastAPI(title="synthetic-assistant",
                  description="The shape of a governed assistant, with "
                              "invented insides.")
    app.state.agent = agent
    app.state.log = log
    app.state.settings = settings

    class ChatIn(BaseModel):
        messages: list[dict] = Field(min_length=1)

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
            result = request.app.state.agent.turn(body.messages)
        except Exception as e:  # never leak internals to the UI
            return JSONResponse(status_code=500,
                                content={"error": f"turn failed: {type(e).__name__}"})
        return result

    @app.get("/receipts")
    def receipts(request: Request):
        log = request.app.state.log
        valid, problems = log.verify()
        return {
            "receipts": log.read(),
            "chain_valid": valid,
            "problems": problems,
            "synthetic": True,
        }

    @app.get("/", response_class=HTMLResponse)
    def index():
        return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8"))

    return app


app = create_app()
