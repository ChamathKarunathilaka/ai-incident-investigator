import { SeverityBadge } from './SeverityBadge';
import { StatusBadge } from './StatusBadge';
import { relativeTime, formatTimestamp } from '../lib/time';
import type { Incident } from '../types/incident';

export function IncidentCard({
  incident,
  selected,
  onSelect,
}: {
  incident: Incident;
  selected: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <li>
      <button
        type="button"
        className={`incident-card${selected ? ' incident-card-selected' : ''}`}
        onClick={() => onSelect(incident.incidentId)}
        aria-current={selected}
      >
        <div className="incident-card-top">
          <SeverityBadge severity={incident.severity} />
          <StatusBadge status={incident.status} />
        </div>
        <p className="incident-card-title">{incident.title}</p>
        <p className="incident-card-meta">
          <span className="incident-card-type">{incident.incidentType}</span>
          <span aria-hidden="true"> · </span>
          <span>{incident.affectedService}</span>
          {incident.downstreamService ? (
            <>
              <span aria-hidden="true"> &rarr; </span>
              <span>{incident.downstreamService}</span>
            </>
          ) : null}
        </p>
        <p className="incident-card-time" title={formatTimestamp(incident.detectedAt)}>
          Detected {relativeTime(incident.detectedAt)}
        </p>
      </button>
    </li>
  );
}
