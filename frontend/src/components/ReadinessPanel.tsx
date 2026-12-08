import type { Health, Readiness } from "../api";

const labels: Record<string, string> = { language_model: "LM Studio", transcription: "Speech recognition", speech: "Character voice" };
export function ReadinessPanel({ health, readiness, error, onRefresh }: { health?: Health; readiness?: Readiness; error: string; onRefresh: () => void }) {
  return <section className="readiness panel" aria-labelledby="readiness-heading">
    <div className="readiness-title"><div><div className="small-label">LOCAL SERVICES</div><h2 id="readiness-heading">A clear view of what's ready.</h2></div><button className="text-button" onClick={onRefresh}>Recheck services</button></div>
    <div className="engine-grid">
      <div className="engine"><span className={`dot ${health?.state ?? "loading"}`} /><strong>Platform & database</strong><span className="state">{health?.state ?? "checking"}</span><p>{health ? `Schema v${health.database.schema_version} · SQLite ${health.database.sqlite_version}` : "Connecting to your local workspace…"}</p></div>
      {(readiness?.engines ?? []).map(engine => <div className="engine" key={engine.name}><span className={`dot ${engine.state}`} /><strong>{labels[engine.name] ?? engine.name}</strong><span className="state">{engine.state}</span><p>{engine.detail}</p></div>)}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
  </section>;
}

