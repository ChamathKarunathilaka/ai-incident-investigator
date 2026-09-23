from fastapi import FastAPI

from app.api.health import router as health_router

app = FastAPI(
    title="AI Incident Investigator - AI Service",
    description="Step 1 foundation. Only application health is implemented.",
    version="0.1.0",
)
app.include_router(health_router)
