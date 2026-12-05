/** Shared fetch helper: typed JSON in/out, and a typed ApiError so callers
 * (the hooks) can distinguish "not found" from "service unreachable" and
 * show an appropriate message instead of a blank page. */

export class ApiError extends Error {
  readonly status: number | null;

  constructor(message: string, status: number | null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    });
  } catch {
    throw new ApiError(`Could not reach ${url}. Is the service running?`, null);
  }

  if (!response.ok) {
    let detail = '';
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === 'string') detail = body.detail;
      else if (Array.isArray(body.detail)) {
        detail = body.detail.map((item: unknown) => {
          if (item && typeof item === 'object' && 'msg' in item && typeof item.msg === 'string') return item.msg;
          return '';
        }).filter(Boolean).join('; ');
      }
    } catch {
      // response body wasn't JSON - fall through with an empty detail
    }
    throw new ApiError(detail || `${url} returned HTTP ${response.status}`, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(`${url} returned invalid JSON.`, response.status);
  }
}

export function getJson<T>(url: string): Promise<T> {
  return request<T>(url);
}

export function postJson<T>(url: string, body: unknown): Promise<T> {
  return request<T>(url, { method: 'POST', body: JSON.stringify(body) });
}
