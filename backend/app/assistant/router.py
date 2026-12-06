import logging
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from app.assistant.context import InvalidFilter
from app.assistant.preferences import InvalidScoreFilter
from app.assistant.rate_limit import enforce_rate_limit
from app.assistant.schemas import ChatError, ChatErrorResponse, ChatRequest, ChatResult
from app.assistant.service import AssistantUnavailable, respond
from app.db import get_db
from app.rag.embeddings import EmbeddingLoader
from app.rag.factory import get_embedding_loader, get_generation_loader
from app.rag.providers.llm.interface import GenerationLoader


logger = logging.getLogger(__name__)
MAX_BODY_BYTES = 16 * 1024
ERRORS = {
    413: ("payload_too_large", "Mesajı veya konuşma geçmişini kısaltıp tekrar dene."),
    415: ("unsupported_media_type", "İstek JSON biçiminde gönderilmeli."),
    422: ("validation_error", "Mesaj 1–500 karakter olmalı ve konuşma geçmişi geçerli olmalı."),
    429: ("rate_limited", "Çok sık istek gönderildi. Biraz sonra tekrar deneyebilirsin."),
    503: ("assistant_unavailable", "Mekan Asistanı şu anda kullanılamıyor. Biraz sonra tekrar deneyebilirsin."),
    500: ("internal_error", "Mekan Asistanı isteği işleyemedi."),
}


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
                await run_in_threadpool(enforce_rate_limit, request)
                response = await handler(Request(request.scope, receive=limited_receive))
            except RequestValidationError:
                response = _error(422)
            except (InvalidFilter, InvalidScoreFilter) as exc:
                response = _error(422, str(exc))
            except HTTPException as exc:
                status = 422 if exc.status_code == 400 else exc.status_code
                response = _error(
                    status if status in ERRORS else 500,
                    headers=exc.headers if status in ERRORS else None,
                )
            except (AssistantUnavailable, SQLAlchemyError) as exc:
                logger.warning("Assistant unavailable kind=%s", type(exc.__cause__ or exc).__name__)
                response = _error(503)
            except Exception as exc:
                logger.error("Assistant request failed kind=%s", type(exc).__name__)
                response = _error(500)
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle


router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"], route_class=AssistantRoute)


@router.post("/chat", responses={status: {"model": ChatErrorResponse} for status in ERRORS})
def chat(
    body: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    loader: Annotated[EmbeddingLoader, Depends(get_embedding_loader)],
    generation_loader: Annotated[GenerationLoader, Depends(get_generation_loader)],
) -> ChatResult:
    return respond(db, body, loader, generation_loader)
