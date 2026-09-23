export function ProbabilityBar({ label, probability, highlight }: { label: string; probability: number; highlight?: boolean }) {
  const percent = Math.round(probability * 1000) / 10; // one decimal place
  return (
    <div className={`probability-row${highlight ? ' probability-row-top' : ''}`}>
      <span className="probability-label">{label}</span>
      <div
        className="probability-track"
        role="progressbar"
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={`${label} probability ${percent}%`}
      >
        <div className="probability-fill" style={{ width: `${percent}%` }} />
      </div>
      <span className="probability-value">{percent.toFixed(1)}%</span>
    </div>
  );
}
