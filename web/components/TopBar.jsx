"use client";

import { useSyncExternalStore } from "react";
import { store } from "@/lib/store";

const ICONS = {
  settings: (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="3.2" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  ),
};

const LABELS = {
  online: "Backend online",
  offline: "Backend offline",
  connecting: "Connecting",
};

export default function TopBar() {
  const state = useSyncExternalStore(store.subscribe, store.get, store.getServerSnapshot);

  return (
    <header className="topbar">
      <div className="brand">
        <span className="brand-dot" />
        <span className="brand-name">ZEPHYR</span>
      </div>
      <div className="topbar-right">
        <span className={`status-pill ${state.backend}`}>
          <span className="dot" />
          <span className="status-pill-text">{LABELS[state.backend]}</span>
        </span>
        <button
          className="icon-btn"
          title="Settings"
          aria-label="Settings"
          onClick={() => store.set({ settingsOpen: true })}
        >
          {ICONS.settings}
        </button>
      </div>
    </header>
  );
}
