import { formatTimestamp } from '../lib/time';
import type { IncidentEvidence } from '../types/incident';

/** Shows every field Step 5 recorded per evidence item - nothing is hidden
 * behind a vague summary, per the dashboard requirements. */
export function EvidencePanel({ evidence }: { evidence: IncidentEvidence[] }) {
  if (evidence.length === 0) {
    return <p className="state state-empty">No evidence was recorded for this incident.</p>;
  }
  return (
    <ul className="evidence-list">
      {evidence.map((item, index) => (
        <li key={index} className="evidence-item">
          <div className="evidence-item-row">
            <span className="evidence-signal">{item.signal}</span>
            <span className="evidence-value">
              {item.value} <span className="evidence-threshold-label">(threshold {item.threshold})</span>
            </span>
          </div>
          <p className="evidence-details">{item.details}</p>
          <dl className="evidence-meta">
            <div>
              <dt>Window</dt>
              <dd>{item.windowSeconds}s</dd>
            </div>
            <div>
              <dt>Time</dt>
              <dd title={item.timestamp}>{formatTimestamp(item.timestamp)}</dd>
            </div>
            {item.eventId ? (
              <div>
                <dt>Kafka event ID</dt>
                <dd className="evidence-mono">{item.eventId}</dd>
              </div>
            ) : null}
            {item.correlationId ? (
              <div>
                <dt>Correlation ID</dt>
                <dd className="evidence-mono">{item.correlationId}</dd>
              </div>
            ) : null}
          </dl>
        </li>
      ))}
    </ul>
  );
}
