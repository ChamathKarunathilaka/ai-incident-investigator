/** Mirrors ai-service's Step 6 PredictResponse exactly
 * (ai-service/app/api/ml_root_cause.py) - FastAPI/pydantic serializes these
 * field names as-is (snake_case), unlike the Java backend's camelCase. */

export interface RootCauseCandidate {
  service: string;
  probability: number;
}

export interface RootCauseSupportingFeature {
  feature: string;
  importance: number;
}

export interface RootCausePrediction {
  model_version: string;
  prediction: { root_cause: string; confidence: number };
  ranked_candidates: RootCauseCandidate[];
  supporting_features: RootCauseSupportingFeature[];
  disclaimer: string;
}
