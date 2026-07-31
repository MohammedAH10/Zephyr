"use client";

import { useEffect, useSyncExternalStore } from "react";
import { store } from "@/lib/store";
import { checkHealth } from "@/lib/voice";
import CubeScene from "@/components/CubeScene";
import TopBar from "@/components/TopBar";
import StatusArea from "@/components/StatusArea";
import BottomBar from "@/components/BottomBar";
import HistoryDrawer from "@/components/HistoryDrawer";
import SettingsModal from "@/components/SettingsModal";

function Toast() {
  const state = useSyncExternalStore(store.subscribe, store.get, store.getServerSnapshot);
  const t = state.toast;
  return (
    <div className={`toast ${t ? "" : "hidden"} ${t?.isError ? "error" : ""}`}>
      {t?.message ?? ""}
    </div>
  );
}

export default function ZephyrApp() {
  const state = useSyncExternalStore(store.subscribe, store.get, store.getServerSnapshot);

  useEffect(() => {
    document.body.className = `state-${state.phase}`;
  }, [state.phase]);

  useEffect(() => {
    checkHealth();
    const id = setInterval(checkHealth, 4000);
    return () => clearInterval(id);
  }, []);

  return (
    <>
      <div className="ethereal-bg" />
      <div className="ethereal-halo" />
      <CubeScene />
      <TopBar />
      <main className="stage-wrap">
        <StatusArea />
      </main>
      <BottomBar />
      <HistoryDrawer />
      <SettingsModal />
      <Toast />
    </>
  );
}
