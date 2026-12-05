import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/http';

export type AsyncStatus = 'loading' | 'success' | 'error';

export interface AsyncState<T> {
  data: T | undefined;
  status: AsyncStatus;
  error: string | null;
  refresh: () => void;
}

/** Runs `load` on mount and whenever `deps` change, tracking
 * loading/success/error state so components never have to guess whether an
 * empty result means "still loading", "genuinely empty" or "failed". */
export function useAsync<T>(load: () => Promise<T>, deps: ReadonlyArray<unknown>): AsyncState<T> {
  const [data, setData] = useState<T>();
  const [status, setStatus] = useState<AsyncStatus>('loading');
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);

  const run = useCallback(() => {
    const id = ++requestId.current;
    setStatus('loading');
    setError(null);
    Promise.resolve().then(load).then(
      (result) => {
        if (id !== requestId.current) return; // a newer request superseded this one
        setData(result);
        setStatus('success');
      },
      (err: unknown) => {
        if (id !== requestId.current) return;
        setError(err instanceof ApiError ? err.message : 'Unexpected error.');
        setStatus('error');
      },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    run();
    return () => { ++requestId.current; };
  }, [run]);

  return { data, status, error, refresh: run };
}
