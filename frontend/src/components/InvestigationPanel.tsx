import { EvidenceTypeBadge } from './EvidenceTypeBadge';
import { Timeline } from './Timeline';
import { ErrorState } from './ErrorState';
import { useInvestigation } from '../hooks/useInvestigation';

export function InvestigationPanel({ incidentId }: { incidentId: string }) {
  const { status, data, error, run } = useInvestigation(incidentId);

  return (
    <div className="investigation-panel">
      <div className="investigation-header">
        <button
          type="button"
          className="button button-primary"
          onClick={run}
          disabled={status === 'loading'}
        >
          {status === 'loading' ? 'Investigating...' : data ? 'Re-run investigation' : 'Investigate Incident'}
        </button>
        {status === 'loading' ? (
          <p className="state state-loading" role="status" aria-live="polite">
            AI investigation in progress...
          </p>
        ) : null}
      </div>

      {status === 'error' ? (
        <ErrorState message={`AI investigation service unavailable. ${error ?? ''}`} onRetry={run} />
      ) : null}

      {status === 'idle' ? (
        <p className="state state-empty">
          Not yet investigated. Investigating gathers this incident&apos;s evidence, the Step 6
          root-cause prediction, and live telemetry, then asks the configured LLM to reason about
          them (or produces a deterministic evidence-only report if no LLM is configured).
        </p>
      ) : null}

      {data ? (
        <div className="investigation-result">
          <div className="generated-by-banner" data-generated-by={data.generated_by}>
            {data.generated_by === 'llm' ? (
              <span>
                LLM-generated investigation &mdash; provider <strong>{data.provider}</strong>
                {data.model_name ? (
                  <>
                    {' '}
                    &middot; model <strong>{data.model_name}</strong>
                  </>
                ) : null}
              </span>
            ) : (
              <span>
                Evidence-based fallback &mdash; no LLM produced this result (see investigation
                notes below)
              </span>
            )}
          </div>

          <section aria-labelledby="investigation-summary-heading">
            <h3 id="investigation-summary-heading">Summary</h3>
            <p>{data.summary}</p>
          </section>

          <section aria-labelledby="investigation-root-cause-heading">
            <h3 id="investigation-root-cause-heading">Likely Root Cause</h3>
            <p className="root-cause-service">{data.likely_root_cause.service}</p>
            <p className="root-cause-confidence">
              Confidence: {(data.likely_root_cause.confidence * 100).toFixed(1)}%
            </p>
            <p className="reasoning">{data.likely_root_cause.reasoning}</p>
          </section>

          <section aria-labelledby="investigation-timeline-heading">
            <h3 id="investigation-timeline-heading">Timeline</h3>
            <Timeline entries={data.timeline} />
          </section>

          <section aria-labelledby="investigation-evidence-heading">
            <h3 id="investigation-evidence-heading">Evidence</h3>
            {data.evidence.length === 0 ? (
              <p className="state state-empty">No evidence items were returned.</p>
            ) : (
              <ul className="investigation-evidence-list">
                {data.evidence.map((item, index) => (
                  <li key={index}>
                    <EvidenceTypeBadge type={item.type} />
                    <span className="evidence-signal">{item.signal}</span>
                    {item.value !== null ? <span className="evidence-value">{item.value}</span> : null}
                    <p className="evidence-details">{item.interpretation}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="contradicting-evidence-heading">
            <h3 id="contradicting-evidence-heading">Contradicting Evidence</h3>
            {data.contradicting_evidence.length === 0 ? (
              <p className="state state-empty">None identified.</p>
            ) : (
              <ul className="plain-list">
                {data.contradicting_evidence.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="missing-evidence-heading">
            <h3 id="missing-evidence-heading">Missing Evidence</h3>
            {data.missing_evidence.length === 0 ? (
              <p className="state state-empty">None identified.</p>
            ) : (
              <ul className="plain-list">
                {data.missing_evidence.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="recommended-checks-heading">
            <h3 id="recommended-checks-heading">Recommended Checks</h3>
            {data.recommended_checks.length === 0 ? (
              <p className="state state-empty">None provided.</p>
            ) : (
              <ol className="plain-list">
                {data.recommended_checks.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ol>
            )}
          </section>

          <section aria-labelledby="recommended-actions-heading">
            <h3 id="recommended-actions-heading">Recommended Actions</h3>
            {data.recommended_actions.length === 0 ? (
              <p className="state state-empty">None provided.</p>
            ) : (
              <ul className="plain-list">
                {data.recommended_actions.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="investigation-notes-heading">
            <h3 id="investigation-notes-heading">Investigation Notes</h3>
            <p className="investigation-notes">{data.investigation_notes}</p>
          </section>
        </div>
      ) : null}
    </div>
  );
}
