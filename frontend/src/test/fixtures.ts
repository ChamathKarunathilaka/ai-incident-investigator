import type { Incident } from '../types/incident';
import type { RootCausePrediction } from '../types/rootCause';
import type { InvestigationResult } from '../types/investigation';

export const sampleIncident: Incident = {
  incidentId: '11111111-1111-1111-1111-111111111111',
  detectedAt: '2026-09-24T10:00:00Z',
  updatedAt: '2026-09-24T10:01:00Z',
  resolvedAt: null,
  incidentType: 'PAYMENT_FAILURE',
  severity: 'HIGH',
  affectedService: 'payment-service',
  downstreamService: null,
  title: 'PAYMENT FAILURE: payment-service',
  description: 'Repeated payment failure',
  status: 'OPEN',
  evidence: [
    {
      timestamp: '2026-09-24T10:00:00Z',
      signal: 'PAYMENT_FAILURE',
      value: 5,
      threshold: 3,
      windowSeconds: 60,
      details: 'Distinct Kafka event IDs in rolling event-time window',
      eventId: '22222222-2222-2222-2222-222222222222',
      correlationId: 'corr-1',
    },
  ],
  correlationId: 'corr-1',
  source: 'KAFKA',
};

export const sampleRootCause: RootCausePrediction = {
  model_version: 'rf-baseline-1.0.0',
  prediction: { root_cause: 'payment-service', confidence: 0.685 },
  ranked_candidates: [
    { service: 'payment-service', probability: 0.685 },
    { service: 'order-service', probability: 0.15 },
    { service: 'inventory-service', probability: 0.135 },
    { service: 'user-service', probability: 0.03 },
  ],
  supporting_features: [{ feature: 'payment_failure_event_count', importance: 0.19 }],
  disclaimer: 'Ranked by a classical ML model trained on simulated controlled-failure scenarios.',
};

export const sampleInvestigation: InvestigationResult = {
  investigation_id: '33333333-3333-3333-3333-333333333333',
  incident_id: sampleIncident.incidentId,
  generated_by: 'fallback',
  provider: 'openai',
  model_name: null,
  summary: 'PAYMENT_FAILURE incident on payment-service.',
  likely_root_cause: {
    service: 'payment-service',
    confidence: 0.635,
    reasoning: 'The Step 6 classifier ranked payment-service highest.',
  },
  timeline: ['2026-09-24T10:00:00Z: incident detected as PAYMENT_FAILURE on payment-service.'],
  evidence: [
    { type: 'observed', signal: 'PAYMENT_FAILURE', value: '5', interpretation: 'Recorded incident evidence.' },
    { type: 'ml_prediction', signal: 'root_cause_probability[payment-service]', value: '0.635', interpretation: 'Step 6 output.' },
  ],
  contradicting_evidence: [],
  missing_evidence: ['No deployment history is available in this system.'],
  recommended_checks: ['Review payment-service logs and configuration.'],
  recommended_actions: ['Escalate to the payment-service team if confirmed.'],
  investigation_notes: 'This is a DETERMINISTIC FALLBACK investigation.',
  created_at: '2026-09-24T10:02:00Z',
};
