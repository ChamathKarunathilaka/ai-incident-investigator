import { renderHook, waitFor } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useAsync } from './useAsync';
import { ApiError } from '../api/http';

it('reports synchronous loader failures through the error state', async () => {
  const { result } = renderHook(() => useAsync(() => { throw new ApiError('unavailable', 503); }, []));
  await waitFor(() => expect(result.current.status).toBe('error'));
  expect(result.current.error).toBe('unavailable');
});
