"use client";

import { useRef, useSyncExternalStore } from "react";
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
  const inputRef = useRef(null);

  const submit = (e) => {
    e.preventDefault();
    const text = inputRef.current?.value?.trim();
    if (!text) return;
    import("@/lib/voice").then((v) => v.sendPrompt(text));
    if (inputRef.current) inputRef.current.value = "";
  };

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
          onClick={() => import("@/lib/voice").then((v) => v.sendPrompt("Research how to build a RAG chatbot, then walk me through it"))}
        >
          <span className="chip-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
            </svg>
          </span>
          Research &amp; build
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

      <form className="text-input" onSubmit={submit}>
        <input
          ref={inputRef}
          type="text"
          placeholder="Ask Zephyr anything... e.g. build a voice assistant"
          aria-label="Message Zephyr"
        />
        <button type="submit" aria-label="Send">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <path d="m22 2-7 20-4-9-9-4 20-7z" />
          </svg>
        </button>
      </form>
    </div>
  );
}
