import { vi } from 'vitest';

export type MockRoute = { match: (url: string) => boolean; status: number; body?: unknown };

/** Installs a global.fetch mock that resolves routes in order; the first
 * matching route wins. Restores nothing automatically - call this again (or
 * vi.restoreAllMocks()) between tests as usual. */
export function installMockFetch(routes: MockRoute[]) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === 'string' ? input : input.toString();
    const route = routes.find((candidate) => candidate.match(url));
    if (!route) {
      throw new Error(`No mock route matched ${url}`);
    }
    return {
      ok: route.status >= 200 && route.status < 300,
      status: route.status,
      json: async () => route.body,
    } as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}
