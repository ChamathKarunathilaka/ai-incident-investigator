import type { IncidentSeverity } from '../types/incident';

const SEVERITY_META: Record<IncidentSeverity, { label: string; icon: string; className: string }> = {
  CRITICAL: { label: 'Critical', icon: '●', className: 'severity-critical' },
  HIGH: { label: 'High', icon: '●', className: 'severity-high' },
  MEDIUM: { label: 'Medium', icon: '▲', className: 'severity-medium' },
};

/** Severity is never conveyed by color alone: an icon and a text label are
 * always present too (see docs/architecture.md's accessibility notes). */
export function SeverityBadge({ severity }: { severity: IncidentSeverity }) {
  const meta = SEVERITY_META[severity];
  return (
    <span className={`badge ${meta.className}`}>
      <span aria-hidden="true">{meta.icon}</span> {meta.label}
    </span>
  );
}
