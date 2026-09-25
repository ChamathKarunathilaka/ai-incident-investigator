# Single-stage: unlike the Java services, there is no separate "build tool
# vs runtime" split for a pure-Python app - pip installs published wheels
# (numpy/pandas/scikit-learn/scipy/fastapi/etc. all ship manylinux wheels),
# so a build stage would not remove anything meaningful from the final image.
FROM python:3.12-slim

RUN useradd --create-home --shell /usr/sbin/nologin appuser
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# app/ (code), data/ and models/ (the committed training dataset and
# pre-trained Step 6 artifact - see docs/ml-root-cause.md) ship in the
# image; scripts/ and tests/ do not (see .dockerignore) since they are
# development-time tools, not runtime dependencies.
COPY app ./app
COPY data ./data
COPY models ./models

RUN chown -R appuser:appuser /app
USER appuser

# LLM_API_KEY is intentionally NOT set here - see .env.example. Leaving it
# unset makes the investigation agent use its deterministic fallback
# (see docs/ai-investigation.md); it is never baked into the image.
ENV PYTHONUNBUFFERED=1

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=6 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)" || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
