import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { IncidentDetail } from './IncidentDetail';
import { installMockFetch } from '../test/mockFetch';
import { sampleIncident, sampleRootCause } from '../test/fixtures';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('IncidentDetail', () => {
  it('renders real incident details and evidence once loaded', async () => {
    installMockFetch([
      { match: (url) => url.includes('/api/ml/root-cause/for-incident'), status: 200, body: sampleRootCause },
      { match: (url) => url.includes('/api/incidents/'), status: 200, body: sampleIncident },
    ]);

    render(<IncidentDetail incidentId={sampleIncident.incidentId} />);

    await waitFor(() => expect(screen.getByText(sampleIncident.incidentId)).toBeInTheDocument());
    expect(screen.getAllByText('PAYMENT_FAILURE').length).toBeGreaterThan(0);
    expect(screen.getByText(sampleIncident.description)).toBeInTheDocument();
    expect(screen.getByText('Distinct Kafka event IDs in rolling event-time window')).toBeInTheDocument();
  });

  it('shows the real root-cause prediction with labeled probabilities', async () => {
    installMockFetch([
      { match: (url) => url.includes('/api/ml/root-cause/for-incident'), status: 200, body: sampleRootCause },
      { match: (url) => url.includes('/api/incidents/'), status: 200, body: sampleIncident },
    ]);

    render(<IncidentDetail incidentId={sampleIncident.incidentId} />);

    await waitFor(() => expect(screen.getAllByText('payment-service').length).toBeGreaterThan(0));
    expect(await screen.findByText('68.5%')).toBeInTheDocument();
    expect(screen.getByText(sampleRootCause.disclaimer)).toBeInTheDocument();
  });

  it('shows a backend error state instead of a blank page', async () => {
    installMockFetch([
      { match: (url) => url.includes('/api/incidents/'), status: 500, body: { detail: 'down' } },
    ]);
    render(<IncidentDetail incidentId={sampleIncident.incidentId} />);
    await waitFor(() => expect(screen.getByText(/Unable to reach incident backend/i)).toBeInTheDocument());
  });
});
