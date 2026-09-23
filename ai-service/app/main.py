import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.investigations import router as investigations_router
from app.api.ml_root_cause import router as ml_root_cause_router

app = FastAPI(
    title="AI Incident Investigator - AI Service",
    description="Step 6 ML root-cause baseline + Step 7 LLM investigation agent.",
    version="0.1.0",
)

# Step 8: the smallest CORS opening needed for the local React dashboard to
# call this service directly from the browser - an explicit origin
# allowlist (no wildcard), matching the backend's own CORS_ALLOWED_ORIGINS.
_allowed_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(ml_root_cause_router)
app.include_router(investigations_router)
