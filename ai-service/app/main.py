from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.ml_root_cause import router as ml_root_cause_router

app = FastAPI(
    title="AI Incident Investigator - AI Service",
    description="Step 6: deterministic ML root-cause prediction baseline.",
    version="0.1.0",
)
app.include_router(health_router)
app.include_router(ml_root_cause_router)
