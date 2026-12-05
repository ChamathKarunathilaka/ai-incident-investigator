import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, getJson, postJson } from './http';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('getJson', () => {
  it('classifies malformed successful responses as API errors', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200,
      json: async () => { throw new SyntaxError('invalid'); } }) as unknown as Response));
    await expect(getJson('/test')).rejects.toMatchObject({ name: 'ApiError', status: 200, message: '/test returned invalid JSON.' });
  });
  it('accepts an empty 204 response without parsing JSON', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 204 }) as Response));
    await expect(getJson('/test')).resolves.toBeUndefined();
  });
  it('formats FastAPI validation details as readable messages', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 422,
      json: async () => ({ detail: [{ msg: 'Field required' }, { msg: 'Invalid UUID' }] }) }) as Response));
    await expect(getJson('/test')).rejects.toMatchObject({ status: 422, message: 'Field required; Invalid UUID' });
  });
  it('returns parsed JSON on success', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ hello: 'world' }) }) as Response),
    );
    await expect(getJson('http://example.test/thing')).resolves.toEqual({ hello: 'world' });
  });

  it('throws ApiError with the status code on a non-2xx response', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, status: 404, json: async () => ({ detail: 'not found' }) }) as Response),
    );
    await expect(getJson('http://example.test/thing')).rejects.toMatchObject({ status: 404, message: 'not found' });
  });

  it('throws an ApiError with a null status when the network request fails outright', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new Error('network down');
      }),
    );
    const promise = getJson('http://example.test/thing');
    await expect(promise).rejects.toBeInstanceOf(ApiError);
    await expect(promise).rejects.toMatchObject({ status: null });
  });
});

describe('postJson', () => {
  it('sends a JSON body and returns the parsed response', async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ id: '1' }) }) as Response);
    vi.stubGlobal('fetch', fetchMock);
    await postJson('http://example.test/thing', { incident_id: 'abc' });
    expect(fetchMock).toHaveBeenCalledWith(
      'http://example.test/thing',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ incident_id: 'abc' }) }),
    );
  });
});
