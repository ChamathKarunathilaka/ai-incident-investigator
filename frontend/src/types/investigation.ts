/** Mirrors ai-service's Step 7 InvestigationResult exactly
 * (ai-service/app/investigation/schema.py). */

export type InvestigationEvidenceType = 'observed' | 'ml_prediction' | 'inference' | 'missing';
export type GeneratedBy = 'llm' | 'fallback';

export interface InvestigationEvidenceItem {
  type: InvestigationEvidenceType;
  signal: string;
  value: string | null;
  interpretation: string;
}

export interface RootCauseHypothesis {
  service: string;
  confidence: number;
  reasoning: string;
}

export interface InvestigationResult {
  investigation_id: string;
  incident_id: string;
  generated_by: GeneratedBy;
  provider: string;
  model_name: string | null;
  summary: string;
  likely_root_cause: RootCauseHypothesis;
  timeline: string[];
  evidence: InvestigationEvidenceItem[];
  contradicting_evidence: string[];
  missing_evidence: string[];
  recommended_checks: string[];
  recommended_actions: string[];
  investigation_notes: string;
  created_at: string;
}
