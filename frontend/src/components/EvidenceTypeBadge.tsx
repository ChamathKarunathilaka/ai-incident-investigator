import type { InvestigationEvidenceType } from '../types/investigation';

const META: Record<InvestigationEvidenceType, { label: string; className: string }> = {
  observed: { label: 'OBSERVED', className: 'evidence-observed' },
  ml_prediction: { label: 'ML PREDICTION', className: 'evidence-ml' },
  inference: { label: 'INFERENCE', className: 'evidence-inference' },
  missing: { label: 'MISSING', className: 'evidence-missing' },
};

/** This badge is the visual anchor of Step 7's core safety property: a
 * claim must never look like a fact when it is actually an inference. */
export function EvidenceTypeBadge({ type }: { type: InvestigationEvidenceType }) {
  const meta = META[type];
  return <span className={`badge badge-tag ${meta.className}`}>{meta.label}</span>;
}
