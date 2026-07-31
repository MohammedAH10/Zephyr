"use client";

import { useSyncExternalStore } from "react";
import { store } from "@/lib/store";

const STATUS = {
  idle: "Ready. Tap the mic to begin.",
  listening: "I\u2019m listening...",
  processing: "Thinking...",
  speaking: "Speaking...",
};

export default function StatusArea() {
  const state = useSyncExternalStore(store.subscribe, store.get, store.getServerSnapshot);
  const { phase, dialog } = state;

  return (
    <div className="stage">
      <div className="stage-glow" />
      <div className="stage-caption">
        <p className="status-text">{STATUS[phase]}</p>
        <p className="status-label">ZEPHYR INTELLIGENCE MATRIX</p>
      </div>

      <div className={`dialog ${dialog.length ? "" : "hidden"}`}>
        {dialog.map((entry, i) => (
          <div className={`dialog-row ${entry.role === "you" ? "you" : ""}`} key={i}>
            <span className="dialog-tag">{entry.role === "you" ? "YOU" : "ZEPHYR"}</span>
            <p className="dialog-text">{entry.text}</p>
          </div>
        ))}
      </div>

      <div className="chips">
        <button
          className="glass-button"
          onClick={() => import("@/lib/voice").then((v) => v.sendPrompt("What important research did you find?"))}
        >
          <span className="chip-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="11" cy="11" r="7" /><path d="m21 21-4.35-4.35" />
            </svg>
          </span>
          What&apos;s new in research?
        </button>
        <button
          className="glass-button"
          onClick={() => import("@/lib/voice").then((v) => v.sendPrompt("Give me the briefing"))}
        >
          <span className="chip-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M4 6h16M4 12h16M4 18h10" />
            </svg>
          </span>
          Give me a briefing
        </button>
        <button
          className="glass-button"
          onClick={() => import("@/lib/voice").then((v) => v.sendPrompt("What can you do?"))}
        >
          <span className="chip-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 2a4 4 0 0 1 4 4v6a4 4 0 0 1-8 0V6a4 4 0 0 1 4-4z" /><path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v3" />
            </svg>
          </span>
          What can you do?
        </button>
      </div>
    </div>
  );
}
