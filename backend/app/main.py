from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from app.places import admin_router, public_router


class HealthResponse(BaseModel):
    status: Literal["ok"]


app = FastAPI(title="Mekan Değerlendirme API", version="0.1.0")
app.include_router(public_router)
app.include_router(admin_router)


@app.get("/health")
async def health() -> HealthResponse:
    return HealthResponse(status="ok")
