"use client";

import { useState, useSyncExternalStore } from "react";
import { store } from "@/lib/store";

export default function SettingsModal() {
  const state = useSyncExternalStore(store.subscribe, store.get, store.getServerSnapshot);
  const [value, setValue] = useState(state.backendUrl);

  const save = () => {
    const url = value.trim().replace(/\/+$/, "");
    if (url) {
      localStorage.setItem("zephyr.backend", url);
      window.location.reload();
    }
  };

  return (
    <div className={`modal ${state.settingsOpen ? "" : "hidden"}`} onClick={(e) => {
      if (e.target === e.currentTarget) store.set({ settingsOpen: false });
    }}>
      <div className="modal-card">
        <div className="modal-header">
          <span className="drawer-title">Settings</span>
          <button className="icon-btn" aria-label="Close" onClick={() => store.set({ settingsOpen: false })}>
            &#10005;
          </button>
        </div>
        <label className="field-label" htmlFor="backend-url">Backend URL</label>
        <input
          id="backend-url"
          className="field-input"
          type="text"
          spellCheck="false"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <button className="glass-button modal-save" onClick={save}>Save</button>
        <p className="modal-hint">
          Defaults to <code>NEXT_PUBLIC_BACKEND_URL</code>. Saving here stores an override in this
          browser, so use it to point at a local backend on port 8000.
        </p>
      </div>
    </div>
  );
}
