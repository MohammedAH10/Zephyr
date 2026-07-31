"use client";

import { useSyncExternalStore } from "react";
import { store, toast } from "@/lib/store";
import { startListening, stopListening, isListening } from "@/lib/voice";

export default function BottomBar() {
  const state = useSyncExternalStore(store.subscribe, store.get, store.getServerSnapshot);
  const listening = state.phase === "listening";

  return (
    <footer className="bottombar">
      <button className="nav-item" title="History" aria-label="History" onClick={() => store.set({ drawerOpen: true })}>
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 3v5h5" /><path d="M12 7v5l3 3" />
        </svg>
        <span>History</span>
      </button>

      <button
        className="listen-btn"
        title="Toggle listening"
        aria-label="Toggle listening"
        onClick={() => (listening ? stopListening() : startListening())}
      >
        <svg className="listen-icon" viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 2a4 4 0 0 1 4 4v6a4 4 0 0 1-8 0V6a4 4 0 0 1 4-4z" />
          <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
          <path d="M12 19v3" />
        </svg>
        <span className="listen-label">{listening ? "Stop" : "Listen"}</span>
      </button>

      <button className="nav-item" title="Profile" aria-label="Profile" onClick={() => toast("Profile coming soon")}>
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" />
        </svg>
        <span>Profile</span>
      </button>
    </footer>
  );
}
