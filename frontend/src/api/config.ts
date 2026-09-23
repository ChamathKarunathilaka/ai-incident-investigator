/**
 * Centralized backend URLs. Every API module imports from here instead of
 * writing http://127.0.0.1:8081 (etc.) directly - see docs/architecture.md.
 * Override with a .env.local file (VITE_BACKEND_URL / VITE_AI_SERVICE_URL);
 * the defaults below match this project's own documented local ports (the
 * Java backend's own default is 8080, but this project's docs/README note
 * 8081 has been used locally when 8080 was already occupied - adjust to
 * match whichever port your backend is actually running on).
 */
export const BACKEND_URL = (import.meta.env.VITE_BACKEND_URL ?? 'http://127.0.0.1:8081').replace(/\/$/, '');
export const AI_SERVICE_URL = (import.meta.env.VITE_AI_SERVICE_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');
export const PROMETHEUS_URL = (import.meta.env.VITE_PROMETHEUS_URL ?? 'http://127.0.0.1:9090').replace(/\/$/, '');
