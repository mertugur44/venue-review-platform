import asyncio
import logging
import os
from collections.abc import Mapping
from contextlib import suppress
from threading import Event
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from app.assistant import planner as assistant_planner
from app.assistant.planner import ClientDisconnected
from app.assistant.rate_limit import enforce_rate_limit
from app.assistant.schemas import ChatError, ChatErrorResponse, ChatRequest, ChatResult
from app.assistant.service import (
    TIMEOUT_MESSAGE, TRANSIENT_RETRY_AFTER, AssistantUnavailable, current_deadline, current_disconnected, respond,
)
from app.db import get_db
from app.rag.embeddings import EmbeddingLoader
from app.rag.factory import get_embedding_loader, get_generation_loader
from app.rag.providers.http import timeout_seconds
from app.rag.providers.llm.interface import GenerationLoader


logger = logging.getLogger(__name__)
MAX_BODY_BYTES = 16 * 1024
DEFAULT_REQUEST_TIMEOUT_SECONDS = 30.0
DISCONNECT_POLL_SECONDS = 0.05
ERRORS = {
    413: ("payload_too_large", "Mesajı veya konuşma geçmişini kısaltıp tekrar dene."),
    415: ("unsupported_media_type", "İstek JSON biçiminde gönderilmeli."),
    422: ("validation_error", "Mesaj 1–500 karakter olmalı ve konuşma geçmişi geçerli olmalı."),
    429: ("rate_limited", "Çok sık istek gönderildi. Biraz sonra tekrar deneyebilirsin."),
    503: ("assistant_unavailable", "Mekan Asistanı şu anda kullanılamıyor. Biraz sonra tekrar deneyebilirsin."),
    500: ("internal_error", "Mekan Asistanı isteği işleyemedi."),
}


def _request_timeout_seconds() -> float:
    raw = os.getenv("RAG_HOSTED_LLM_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return DEFAULT_REQUEST_TIMEOUT_SECONDS
    try:
        return timeout_seconds(raw)
    except ValueError:
        return DEFAULT_REQUEST_TIMEOUT_SECONDS


def _error(
    status: int,
    message: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    code, default = ERRORS[status]
    body = ChatErrorResponse(error=ChatError(code=code, message=message or default))
    return JSONResponse(status_code=status, content=body.model_dump(), headers=dict(headers or {}))


class AssistantRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            clock = assistant_planner.perf_counter
            started = clock()
            deadline = started + _request_timeout_seconds()
            request.state.assistant_deadline = deadline
            size = 0

            async def limited_receive():
                nonlocal size
                event = await request.receive()
                size += len(event.get("body", b""))
                if size > MAX_BODY_BYTES:
                    raise HTTPException(413)
                return event

            try:
                media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
                if media_type != "application/json":
                    raise HTTPException(415)
                declared = request.headers.get("content-length", "0").strip()
                if not declared.isascii() or not declared.isdecimal():
                    raise HTTPException(422)
                digits = declared.lstrip("0")
                if len(digits) > 5 or int(digits or "0") > MAX_BODY_BYTES:
                    raise HTTPException(413)
                await run_in_threadpool(enforce_rate_limit, request, deadline=deadline, clock=clock)
                response = await handler(Request(request.scope, receive=limited_receive))
                if response.status_code == 200 and clock() >= deadline:
                    raise TimeoutError("Assistant request completed after deadline")
            except RequestValidationError:
                response = _error(422)
            except HTTPException as exc:
                status = 422 if exc.status_code == 400 else exc.status_code
                response = _error(
                    status if status in ERRORS else 500,
                    headers=exc.headers if status in ERRORS else None,
                )
            except ClientDisconnected as exc:
                logger.info(
                    "Assistant client disconnected stage=%s ms=%.1f",
                    exc.stage, (clock() - started) * 1000,
                )
                response = Response(status_code=499)
            except TimeoutError as exc:
                logger.warning(
                    "Assistant unavailable reason=request_timeout kind=%s retry_after=%s ms=%.1f",
                    type(exc).__name__, TRANSIENT_RETRY_AFTER, (clock() - started) * 1000,
                )
                response = _error(
                    503, message=TIMEOUT_MESSAGE, headers={"Retry-After": str(TRANSIENT_RETRY_AFTER)},
                )
            except AssistantUnavailable as exc:
                logger.warning(
                    "Assistant unavailable reason=%s kind=%s retry_after=%s ms=%.1f",
                    exc.reason, type(exc.__cause__ or exc).__name__, exc.retry_after,
                    (clock() - started) * 1000,
                )
                headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
                response = _error(503, message=exc.message, headers=headers)
            except SQLAlchemyError as exc:
                logger.warning(
                    "Assistant unavailable reason=database kind=%s ms=%.1f",
                    type(exc).__name__, (clock() - started) * 1000,
                )
                response = _error(503, headers={"Retry-After": str(TRANSIENT_RETRY_AFTER)})
            except Exception as exc:
                logger.error(
                    "Assistant request failed kind=%s ms=%.1f",
                    type(exc).__name__, (clock() - started) * 1000,
                )
                response = _error(500)
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle


router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"], route_class=AssistantRoute)


@router.post("/chat", responses={status: {"model": ChatErrorResponse} for status in ERRORS})
async def chat(
    request: Request,
    body: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    loader: Annotated[EmbeddingLoader, Depends(get_embedding_loader)],
    generation_loader: Annotated[GenerationLoader, Depends(get_generation_loader)],
) -> ChatResult:
    disconnected = Event()

    async def watch_disconnect():
        while not disconnected.is_set():
            if await request.is_disconnected():
                disconnected.set()
                return
            await asyncio.sleep(DISCONNECT_POLL_SECONDS)

    watcher = asyncio.create_task(watch_disconnect())
    deadline_token = current_deadline.set(getattr(request.state, "assistant_deadline", None))
    disconnected_token = current_disconnected.set(disconnected)
    try:
        return await run_in_threadpool(respond, db, body, loader, generation_loader)
    finally:
        current_disconnected.reset(disconnected_token)
        current_deadline.reset(deadline_token)
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher
