import { IncidentCard } from './IncidentCard';
import { LoadingState } from './LoadingState';
import { ErrorState } from './ErrorState';
import { EmptyState } from './EmptyState';
import { useIncidents } from '../hooks/useIncidents';
import type { IncidentFilter } from '../hooks/useIncidents';
import type { Incident, IncidentSeverity } from '../types/incident';

const SEVERITY_RANK: Record<IncidentSeverity, number> = { CRITICAL: 0, HIGH: 1, MEDIUM: 2 };

function sortIncidents(incidents: Incident[]): Incident[] {
  return [...incidents].sort((a, b) => {
    const severityDiff = SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity];
    if (severityDiff !== 0) return severityDiff;
    return new Date(b.detectedAt).getTime() - new Date(a.detectedAt).getTime();
  });
}

export function IncidentList({
  filter,
  onFilterChange,
  selectedId,
  onSelect,
}: {
  filter: IncidentFilter;
  onFilterChange: (filter: IncidentFilter) => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const { data, status, error, refresh } = useIncidents(filter);

  return (
    <section className="panel incident-list-panel" aria-labelledby="incident-list-heading">
      <div className="panel-header">
        <h2 id="incident-list-heading">Incidents</h2>
        <button type="button" className="button button-secondary" onClick={refresh}>
          Refresh
        </button>
      </div>

      <div className="filter-tabs" role="tablist" aria-label="Incident filter">
        {(['active', 'resolved', 'all'] as const).map((option) => (
          <button
            key={option}
            type="button"
            role="tab"
            aria-selected={filter === option}
            className={`filter-tab${filter === option ? ' filter-tab-active' : ''}`}
            onClick={() => onFilterChange(option)}
          >
            {option === 'active' ? 'Active' : option === 'resolved' ? 'Resolved' : 'All'}
          </button>
        ))}
      </div>

      {status === 'loading' ? <LoadingState label="Loading incidents..." /> : null}
      {status === 'error' ? <ErrorState message={`Unable to reach incident backend. ${error ?? ''}`} onRetry={refresh} /> : null}
      {status === 'success' && data && data.length === 0 ? (
        <EmptyState message={filter === 'active' ? 'No active incidents.' : 'No incidents to show.'} />
      ) : null}

      {status === 'success' && data && data.length > 0 ? (
        <ul className="incident-list">
          {sortIncidents(data).map((incident) => (
            <IncidentCard
              key={incident.incidentId}
              incident={incident}
              selected={incident.incidentId === selectedId}
              onSelect={onSelect}
            />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
