import { useState } from 'react';
import { SystemStatusBar } from '../components/SystemStatusBar';
import { IncidentList } from '../components/IncidentList';
import { IncidentDetail } from '../components/IncidentDetail';
import { EmptyState } from '../components/EmptyState';
import type { IncidentFilter } from '../hooks/useIncidents';

export function Dashboard() {
  const [filter, setFilter] = useState<IncidentFilter>('active');
  const [selectedId, setSelectedId] = useState<string | null>(null);

  return (
    <div className="dashboard">
      <header className="dashboard-header">
        <h1>AI Incident Investigator</h1>
        <SystemStatusBar />
      </header>

      <div className="dashboard-body">
        <IncidentList filter={filter} onFilterChange={setFilter} selectedId={selectedId} onSelect={setSelectedId} />

        <div className="detail-column">
          {selectedId ? (
            <IncidentDetail incidentId={selectedId} />
          ) : (
            <div className="panel">
              <EmptyState message="Select an incident to view its details, root-cause analysis and AI investigation." />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
