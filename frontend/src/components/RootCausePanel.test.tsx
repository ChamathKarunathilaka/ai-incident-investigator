import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { RootCausePanel } from './RootCausePanel';
vi.mock('../hooks/useRootCause', () => ({ useRootCause: () => ({ status: 'success', data: { ranked_candidates: [] } }) }));
it('renders an empty state when prediction has no candidates', () => {
  render(<RootCausePanel incidentId="incident" />);
  expect(screen.getByText('No root-cause candidates are available for this incident.')).toBeInTheDocument();
});
