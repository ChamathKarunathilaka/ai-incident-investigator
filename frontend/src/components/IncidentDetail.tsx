import { SeverityBadge } from './SeverityBadge';
import { StatusBadge } from './StatusBadge';
import { EvidencePanel } from './EvidencePanel';
import { RootCausePanel } from './RootCausePanel';
import { InvestigationPanel } from './InvestigationPanel';
import { LoadingState } from './LoadingState';
import { ErrorState } from './ErrorState';
import { useIncident } from '../hooks/useIncident';
import { formatTimestamp } from '../lib/time';

export function IncidentDetail({ incidentId }: { incidentId: string }) {
  const { data: incident, status, error, refresh } = useIncident(incidentId);

  if (status === 'loading') return <LoadingState label="Loading incident..." />;
  if (status === 'error') {
    return <ErrorState message={`Unable to reach incident backend. ${error ?? ''}`} onRetry={refresh} />;
  }
  if (!incident) return null;

  return (
    <div className="incident-detail">
      <section className="panel" aria-labelledby="incident-details-heading">
        <div className="panel-header">
          <h2 id="incident-details-heading">Incident Details</h2>
          <button type="button" className="button button-secondary" onClick={refresh}>
            Refresh
          </button>
        </div>
        <dl className="detail-grid">
          <div>
            <dt>Incident ID</dt>
            <dd className="evidence-mono">{incident.incidentId}</dd>
          </div>
          <div>
            <dt>Type</dt>
            <dd>{incident.incidentType}</dd>
          </div>
          <div>
            <dt>Severity</dt>
            <dd>
              <SeverityBadge severity={incident.severity} />
            </dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>
              <StatusBadge status={incident.status} />
            </dd>
          </div>
          <div>
            <dt>Affected Service</dt>
            <dd>{incident.affectedService}</dd>
          </div>
          <div>
            <dt>Downstream Service</dt>
            <dd>{incident.downstreamService ?? '—'}</dd>
          </div>
          <div>
            <dt>Correlation ID</dt>
            <dd className="evidence-mono">{incident.correlationId ?? '—'}</dd>
          </div>
          <div>
            <dt>Source</dt>
            <dd>{incident.source}</dd>
          </div>
          <div>
            <dt>Detected</dt>
            <dd title={incident.detectedAt}>{formatTimestamp(incident.detectedAt)}</dd>
          </div>
          <div>
            <dt>Last Updated</dt>
            <dd title={incident.updatedAt}>{formatTimestamp(incident.updatedAt)}</dd>
          </div>
          <div>
            <dt>Resolved</dt>
            <dd title={incident.resolvedAt ?? undefined}>
              {incident.resolvedAt ? formatTimestamp(incident.resolvedAt) : '—'}
            </dd>
          </div>
        </dl>
        <p className="incident-description">{incident.description}</p>
      </section>

      <section className="panel" aria-labelledby="root-cause-heading">
        <h2 id="root-cause-heading">Root Cause Analysis</h2>
        <RootCausePanel incidentId={incident.incidentId} />
      </section>

      <section className="panel" aria-labelledby="evidence-heading">
        <h2 id="evidence-heading">Evidence</h2>
        <EvidencePanel evidence={incident.evidence} />
      </section>

      <section className="panel" aria-labelledby="ai-investigation-heading">
        <h2 id="ai-investigation-heading">AI Investigation</h2>
        <InvestigationPanel incidentId={incident.incidentId} />
      </section>
    </div>
  );
}
