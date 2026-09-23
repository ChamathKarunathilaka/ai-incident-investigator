export function Timeline({ entries }: { entries: string[] }) {
  if (entries.length === 0) {
    return <p className="state state-empty">No timeline was provided.</p>;
  }
  return (
    <ol className="timeline">
      {entries.map((entry, index) => (
        <li key={index}>{entry}</li>
      ))}
    </ol>
  );
}
