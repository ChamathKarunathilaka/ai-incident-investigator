# Architecture decisions — Step 1

- Use one monorepo with independently built backend, frontend, and AI service.
  There is no root build orchestrator; each component uses its ecosystem's tools.
- Java owns the future public API and incident/investigation orchestration.
  Incident and investigation will begin as feature packages in the same backend,
  not separate deployable services.
- Python owns future inference and LLM work. Java will call it over HTTP/JSON.
  Python will not receive direct browser requests or own the incident database.
- React uses TypeScript for compile-time checks and future API contracts.
  Keep one application component until real UI features justify more folders.
- Organize Java by feature (currently only health). Keep Python route handlers in
  app/api; add domain/inference modules only when they contain real behavior.
- Use Spring Web and FastAPI/Uvicorn only. No Actuator, database driver, Kafka
  client, UI library, ML package, or LLM SDK is needed for this foundation.
- Health is process liveness only, not dependency readiness or monitoring.
  Both endpoints return HTTP 200 with status UP and their service name.
- All development servers bind to loopback. Ports can be overridden through
  Spring environment variables or Vite/Uvicorn command-line options.
- No cross-service calls or CORS rules exist yet. Add a frontend development
  proxy when browser-to-backend integration is introduced.
- Pin resolved dependencies in the Maven parent, npm lockfile, and Python
  requirements. Upgrade deliberately and re-run the documented checks.
