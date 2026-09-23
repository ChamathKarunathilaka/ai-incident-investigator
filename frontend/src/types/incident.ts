/** Mirrors the Java backend's Incident / Incident.Evidence records exactly
 * (backend/src/main/java/.../incidents/Incident.java) - Jackson serializes
 * record components as camelCase JSON, so these field names match the wire
 * format verbatim, not a converted/idealized shape. */

export type IncidentType =
  | 'SERVICE_UNAVAILABLE'
  | 'HIGH_ERROR_RATE'
  | 'HIGH_LATENCY'
  | 'PAYMENT_FAILURE'
  | 'INVENTORY_FAILURE'
  | 'ORDER_FAILURE'
  | 'DOWNSTREAM_FAILURE';

export type IncidentSeverity = 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type IncidentStatus = 'OPEN' | 'RESOLVED';
export type IncidentSource = 'PROMETHEUS' | 'KAFKA';

export interface IncidentEvidence {
  timestamp: string;
  signal: string;
  value: number;
  threshold: number;
  windowSeconds: number;
  details: string;
  eventId: string | null;
  correlationId: string | null;
}

export interface Incident {
  incidentId: string;
  detectedAt: string;
  updatedAt: string;
  resolvedAt: string | null;
  incidentType: IncidentType;
  severity: IncidentSeverity;
  affectedService: string;
  downstreamService: string | null;
  title: string;
  description: string;
  status: IncidentStatus;
  evidence: IncidentEvidence[];
  correlationId: string | null;
  source: IncidentSource;
}
