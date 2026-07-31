"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { store } from "@/lib/store";

export default function HistoryDrawer() {
  const state = useSyncExternalStore(store.subscribe, store.get, store.getServerSnapshot);
  const [records, setRecords] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!state.drawerOpen) return;
    let cancelled = false;
    setRecords(null);
    setError(null);

    (async () => {
      try {
        const res = await fetch(state.backendUrl + "/intelligence/recent?limit=12", {
          signal: AbortSignal.timeout(5000),
        });
        if (!res.ok) throw new Error(String(res.status));
        const data = await res.json();
        if (!cancelled) setRecords(data.results || []);
      } catch (err) {
        if (!cancelled) setError(String(err.message || err));
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [state.drawerOpen, state.backendUrl]);

  return (
    <aside className={`drawer ${state.drawerOpen ? "" : "hidden"}`}>
      <div className="drawer-header">
        <span className="drawer-title">Recent Intelligence</span>
        <button className="icon-btn" aria-label="Close" onClick={() => store.set({ drawerOpen: false })}>
          &#10005;
        </button>
      </div>
      <div className="drawer-list">
        {error ? (
          <div className="drawer-empty">Could not load records — backend offline?</div>
        ) : records === null ? (
          <div className="drawer-empty">Loading...</div>
        ) : records.length === 0 ? (
          <div className="drawer-empty">
            No intelligence records yet. Run the loop with POST /intelligence/run.
          </div>
        ) : (
          records.map((r) => {
            const date = (r.published_at || r.created_at || "").slice(0, 10);
            const score = r.overall_score != null ? " \u00B7 score " + r.overall_score.toFixed(2) : "";
            return (
              <div className="drawer-item" key={r.id}>
                <div className="di-title">{r.title || "(untitled)"}</div>
                <div className="di-meta">
                  {(r.source || "").toUpperCase()}
                  {date ? " \u00B7 " + date : ""}
                  {score}
                </div>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
