import { AI_SERVICE_URL, BACKEND_URL, PROMETHEUS_URL } from './config';

export type ServiceHealth = 'up' | 'down' | 'checking';

async function checkJsonHealth(url: string): Promise<ServiceHealth> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok) return 'down';
    const body = (await response.json()) as { status?: string };
    return body.status === 'UP' ? 'up' : 'down';
  } catch {
    return 'down';
  } finally {
    clearTimeout(timeout);
  }
}

async function checkPlainTextHealth(url: string): Promise<ServiceHealth> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch(url, { signal: controller.signal });
    return response.ok ? 'up' : 'down';
  } catch {
    return 'down';
  } finally {
    clearTimeout(timeout);
  }
}

export function checkBackend(): Promise<ServiceHealth> {
  return checkJsonHealth(`${BACKEND_URL}/api/health`);
}

export function checkAiService(): Promise<ServiceHealth> {
  return checkJsonHealth(`${AI_SERVICE_URL}/health`);
}

/** Prometheus's own /-/healthy returns plain text, not JSON, and requires
 * --web.cors.origin to be reachable from the browser at all (see
 * simulated-services/docker-compose.yml). */
export function checkPrometheus(): Promise<ServiceHealth> {
  return checkPlainTextHealth(`${PROMETHEUS_URL}/-/healthy`);
}
