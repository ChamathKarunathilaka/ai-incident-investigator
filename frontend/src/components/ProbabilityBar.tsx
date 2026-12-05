export function ProbabilityBar({ label, probability, highlight }: { label: string; probability: number; highlight?: boolean }) {
  const valid = Number.isFinite(probability);
  const percent = valid ? Math.round(Math.min(1, Math.max(0, probability)) * 1000) / 10 : 0;
  return (
    <div className={`probability-row${highlight ? ' probability-row-top' : ''}`}>
      <span className="probability-label">{label}</span>
      <div
        className="probability-track"
        role="progressbar"
        aria-valuenow={valid ? percent : undefined}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={valid ? `${label} probability ${percent}%` : `${label} probability unavailable`}
      >
        <div className="probability-fill" style={{ width: `${percent}%` }} />
      </div>
      <span className="probability-value">{valid ? `${percent.toFixed(1)}%` : 'Unavailable'}</span>
    </div>
  );
}
