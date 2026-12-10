"use client";

const ENV_BACKEND = process.env.NEXT_PUBLIC_BACKEND_URL || "";
const DEFAULT_BACKEND = ENV_BACKEND.replace(/\/+$/, "") || "http://127.0.0.1:8000";

function loadBackendUrl() {
  if (typeof window === "undefined") return DEFAULT_BACKEND;
  return localStorage.getItem("zephyr.backend") || DEFAULT_BACKEND;
}

const state = {
  phase: "idle", // idle | listening | processing | speaking
  backend: "connecting", // connecting | online | offline
  backendUrl: loadBackendUrl(),
  dialog: [],
  toast: null,
  drawerOpen: false,
  settingsOpen: false,
};

const listeners = new Set();

const SERVER_SNAPSHOT = Object.freeze({ ...state });

export const store = {
  get: () => state,
  getServerSnapshot: () => SERVER_SNAPSHOT,
  set(patch) {
    Object.assign(state, patch);
    listeners.forEach((fn) => fn());
  },
  subscribe(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
};

export function pushDialog(role, text) {
  if (!text) return;
  const dialog = [...state.dialog, { role, text }].slice(-30);
  store.set({ dialog });
}

export function toast(message, isError = false) {
  store.set({ toast: { message, isError } });
  setTimeout(() => {
    if (state.toast && state.toast.message === message) {
      store.set({ toast: null });
    }
  }, 4200);
}
