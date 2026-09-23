import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { InvestigationPanel } from './InvestigationPanel';
import { installMockFetch } from '../test/mockFetch';
import { sampleInvestigation } from '../test/fixtures';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('InvestigationPanel', () => {
  it('starts idle, with no investigation triggered yet', () => {
    render(<InvestigationPanel incidentId={sampleInvestigation.incident_id} />);
    expect(screen.getByRole('button', { name: /Investigate Incident/i })).toBeInTheDocument();
    expect(screen.getByText(/Not yet investigated/i)).toBeInTheDocument();
  });

  it('runs the investigation and renders the real structured result on click', async () => {
    installMockFetch([{ match: (url) => url.includes('/api/investigations'), status: 200, body: sampleInvestigation }]);
    render(<InvestigationPanel incidentId={sampleInvestigation.incident_id} />);

    await userEvent.click(screen.getByRole('button', { name: /Investigate Incident/i }));

    await waitFor(() => expect(screen.getByText(sampleInvestigation.summary)).toBeInTheDocument());
    expect(screen.getByText(sampleInvestigation.likely_root_cause.reasoning)).toBeInTheDocument();
    expect(screen.getByText(sampleInvestigation.recommended_checks[0])).toBeInTheDocument();
  });

  it('clearly labels a fallback investigation as not LLM-generated', async () => {
    installMockFetch([{ match: (url) => url.includes('/api/investigations'), status: 200, body: sampleInvestigation }]);
    render(<InvestigationPanel incidentId={sampleInvestigation.incident_id} />);

    await userEvent.click(screen.getByRole('button', { name: /Investigate Incident/i }));

    await waitFor(() => expect(screen.getByText(/Evidence-based fallback/i)).toBeInTheDocument());
    expect(screen.queryByText(/LLM-generated investigation/i)).not.toBeInTheDocument();
  });

  it('labels an LLM-generated investigation distinctly from a fallback', async () => {
    const llmResult = { ...sampleInvestigation, generated_by: 'llm' as const, provider: 'openai', model_name: 'gpt-4o-mini' };
    installMockFetch([{ match: (url) => url.includes('/api/investigations'), status: 200, body: llmResult }]);
    render(<InvestigationPanel incidentId={sampleInvestigation.incident_id} />);

    await userEvent.click(screen.getByRole('button', { name: /Investigate Incident/i }));

    await waitFor(() => expect(screen.getByText(/LLM-generated investigation/i)).toBeInTheDocument());
    expect(screen.getByText('gpt-4o-mini')).toBeInTheDocument();
  });

  it('shows an error state when the AI service is unreachable', async () => {
    installMockFetch([{ match: (url) => url.includes('/api/investigations'), status: 500, body: { detail: 'down' } }]);
    render(<InvestigationPanel incidentId={sampleInvestigation.incident_id} />);

    await userEvent.click(screen.getByRole('button', { name: /Investigate Incident/i }));

    await waitFor(() => expect(screen.getByText(/AI investigation service unavailable/i)).toBeInTheDocument());
  });
});
