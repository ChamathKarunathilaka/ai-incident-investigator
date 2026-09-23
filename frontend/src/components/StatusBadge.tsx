import type { IncidentStatus } from '../types/incident';

export function StatusBadge({ status }: { status: IncidentStatus }) {
  const isOpen = status === 'OPEN';
  return (
    <span className={`badge ${isOpen ? 'status-open' : 'status-resolved'}`}>
      <span aria-hidden="true">{isOpen ? '●' : '✓'}</span> {isOpen ? 'Open' : 'Resolved'}
    </span>
  );
}
