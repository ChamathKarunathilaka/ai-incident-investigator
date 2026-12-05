import { afterEach, expect, it, vi } from 'vitest';
import { checkBackend, checkPrometheus, checkAiService } from './systemStatus';

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });
it.each([checkBackend, checkAiService, checkPrometheus])('bounds stalled health checks', async (check) => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn((_url: string, init: RequestInit) => new Promise((_resolve, reject) => {
    init.signal?.addEventListener('abort', () => reject(new Error('aborted')));
  })));
  const result = check();
  await vi.advanceTimersByTimeAsync(5000);
  await expect(result).resolves.toBe('down');
  expect(vi.getTimerCount()).toBe(0);
});
