import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { IncidentList } from './IncidentList';
import { installMockFetch } from '../test/mockFetch';
import { sampleIncident } from '../test/fixtures';

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderList() {
  return render(
    <IncidentList filter="active" onFilterChange={() => {}} selectedId={null} onSelect={() => {}} />,
  );
}

describe('IncidentList', () => {
  it('shows a loading state before data arrives', () => {
    installMockFetch([{ match: (url) => url.includes('/api/incidents'), status: 200, body: [] }]);
    renderList();
    expect(screen.getByText(/Loading incidents/i)).toBeInTheDocument();
  });

  it('renders real incidents once loaded', async () => {
    installMockFetch([{ match: (url) => url.includes('/api/incidents'), status: 200, body: [sampleIncident] }]);
    renderList();
    await waitFor(() => expect(screen.getByText(sampleIncident.title)).toBeInTheDocument());
    expect(screen.getByText('payment-service')).toBeInTheDocument();
  });

  it('shows an empty state when there are no active incidents', async () => {
    installMockFetch([{ match: (url) => url.includes('/api/incidents'), status: 200, body: [] }]);
    renderList();
    await waitFor(() => expect(screen.getByText(/No active incidents/i)).toBeInTheDocument());
  });

  it('shows an error state when the backend is unreachable', async () => {
    installMockFetch([{ match: (url) => url.includes('/api/incidents'), status: 500, body: { detail: 'boom' } }]);
    renderList();
    await waitFor(() => expect(screen.getByText(/Unable to reach incident backend/i)).toBeInTheDocument());
  });
});
