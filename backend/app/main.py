from contextlib import asynccontextmanager
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.api.routes import (
    chat_router,
    documents_router,
    health_router,
    logs_router,
    memory_router,
    sessions_router,
    stats_router,
    users_router,
)
from app.core.error_handlers import register_exception_handlers
from app.core.settings import settings
from app.database import init_db
from app.middleware import TraceIDMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TraceIDMiddleware)

register_exception_handlers(app)

app.include_router(health_router)
app.include_router(documents_router)
app.include_router(chat_router)
app.include_router(logs_router)
app.include_router(stats_router)
app.include_router(users_router)
app.include_router(sessions_router)
app.include_router(memory_router)