import { act, renderHook, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { useInvestigation } from './useInvestigation';
import { createInvestigation } from '../api/investigations';
import type { InvestigationResult } from '../types/investigation';

vi.mock('../api/investigations', () => ({ createInvestigation: vi.fn() }));

it('resets selection and ignores the previous incident response', async () => {
  let finish!: (value: InvestigationResult) => void;
  vi.mocked(createInvestigation).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const { result, rerender } = renderHook(({ id }) => useInvestigation(id), { initialProps: { id: 'a' } });
  act(() => result.current.run());
  rerender({ id: 'b' });
  await act(async () => finish({ incident_id: 'a' } as InvestigationResult));
  await waitFor(() => expect(result.current.status).toBe('idle'));
  expect(result.current.data).toBeUndefined();
});
