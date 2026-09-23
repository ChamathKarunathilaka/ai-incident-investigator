# AI service

Python 3.12+ / FastAPI / Uvicorn application shell. No AI is implemented.

## Run

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

On macOS/Linux use `python3 -m venv .venv` and `.venv/bin/python`.
No activation or PowerShell execution-policy change is necessary.

GET http://127.0.0.1:8000/health returns HTTP 200:
`{"status":"UP","service":"ai-service"}`.
Generated API documentation is at http://127.0.0.1:8000/docs.
Change the listening port with Uvicorn's --port option; no .env file is required.

## Structure

app/main.py creates FastAPI and registers the router.
app/api/health.py owns the health endpoint and its typed response.
requirements.txt pins the resolved runtime environment, including transitive
dependencies. Check consistency with `python -m pip check` using the venv.

Future prediction and LLM modules will live here when implemented. The Java
backend will call them over HTTP; no integration, model, SDK, dataset, or database
connection exists today.
