from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import api_router
from app.core.config import get_settings
from app.services.plans import PlanLimitError


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Biz-Assist API",
        version="0.1.0",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)

    @app.exception_handler(PlanLimitError)
    async def plan_limit(request: Request, exc: PlanLimitError) -> JSONResponse:
        # 402: the frontend shows the message with an "Upgrade" action.
        return JSONResponse(
            status_code=402,
            content={"detail": exc.message, "code": "plan_limit", "quota": exc.quota},
        )

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    if not settings.r2_enabled:
        settings.media_dir.mkdir(parents=True, exist_ok=True)
        app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")

    return app


app = create_app()
