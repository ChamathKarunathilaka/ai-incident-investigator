import { useSystemStatus } from '../hooks/useSystemStatus';
import type { ServiceHealth } from '../api/systemStatus';

function StatusDot({ health, label, title }: { health: ServiceHealth; label: string; title?: string }) {
  const text = health === 'checking' ? 'Checking' : health === 'up' ? 'Up' : 'Down';
  return (
    <span className={`status-dot status-dot-${health}`} title={title}>
      <span aria-hidden="true">&#9679;</span> {label}: {text}
    </span>
  );
}

/** Direct checks only for services with a browser-reachable HTTP health
 * endpoint (Backend, AI service, Prometheus - the last needs
 * --web.cors.origin, see simulated-services/docker-compose.yml). Kafka has
 * no HTTP API a browser can call, so its tile is explicitly labeled as
 * inferred from backend reachability rather than presented as a real,
 * independent check. */
export function SystemStatusBar() {
  const status = useSystemStatus();
  return (
    <div className="system-status" role="status" aria-label="System status">
      <StatusDot health={status.backend} label="Services" title="Java backend /api/health" />
      <StatusDot
        health={status.kafkaProxiedViaBackend}
        label="Kafka"
        title="No direct browser health check exists for Kafka; this mirrors backend reachability"
      />
      <StatusDot health={status.prometheus} label="Prometheus" title="Prometheus /-/healthy" />
      <StatusDot health={status.aiService} label="AI Service" title="ai-service /health" />
    </div>
  );
}
