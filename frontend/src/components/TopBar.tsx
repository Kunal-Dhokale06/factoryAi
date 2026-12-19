import React, { useEffect, useState } from "react";
import {
  Bell,
  Clock,
  Menu,
  Radio,
  RefreshCw,
  ShieldAlert,
  Wifi,
  WifiOff,
} from "lucide-react";
import type { WsConnectionState } from "../hooks/useFactoryWebSocket";
import type { HealthCheckResponse, NavPageId, SimulationStatus } from "../types/factory";

interface TopBarProps {
  pageTitle: string;
  onOpenMobileMenu: () => void;
  health: HealthCheckResponse | null;
  simulationStatus: SimulationStatus | null;
  wsState: WsConnectionState;
  pendingApprovalsCount: number;
  activeAlertsCount: number;
  refreshing: boolean;
  onRefresh: () => void;
  onNavigate: (page: NavPageId) => void;
}

export const TopBar: React.FC<TopBarProps> = ({
  pageTitle,
  onOpenMobileMenu,
  health,
  simulationStatus,
  wsState,
  pendingApprovalsCount,
  activeAlertsCount,
  refreshing,
  onRefresh,
  onNavigate,
}) => {
  const [now, setNow] = useState(() => new Date());
  const [notifOpen, setNotifOpen] = useState(false);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const totalNotifications = pendingApprovalsCount + activeAlertsCount;
  const factoryOnline = health?.database_connected ?? false;
  const simRunning = simulationStatus?.is_running ?? false;

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between border-b border-[#1F2733] bg-[#0E131A] px-4 sm:px-5">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="rounded-md border border-[#1F2733] bg-[#11161D] p-1.5 text-slate-300 hover:bg-[#171D26] lg:hidden"
          aria-label="Open navigation menu"
        >
          <Menu className="h-4 w-4" />
        </button>

        <h1 className="text-[18px] sm:text-[20px] font-semibold tracking-tight text-slate-50 truncate">
          {pageTitle}
        </h1>

        {/* Global Health & Stream Status */}
        <div className="hidden md:flex items-center gap-2 ml-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[12px] font-medium ${
              factoryOnline
                ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-300"
                : "border-rose-500/35 bg-rose-500/12 text-rose-300"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                factoryOnline ? "bg-emerald-400" : "bg-rose-400"
              }`}
            />
            {factoryOnline ? "System Online" : "System Offline"}
          </span>

          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[12px] font-medium ${
              simRunning
                ? "border-cyan-500/35 bg-cyan-500/12 text-cyan-200"
                : "border-[#2B3647] bg-[#161D27] text-slate-400"
            }`}
          >
            <Radio className="h-3 w-3" />
            Simulator {simRunning ? "Streaming" : "Paused"}
          </span>

          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[12px] font-medium ${
              wsState === "connected"
                ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-300"
                : "border-amber-500/35 bg-amber-500/12 text-amber-300"
            }`}
          >
            {wsState === "connected" ? (
              <Wifi className="h-3 w-3" />
            ) : (
              <WifiOff className="h-3 w-3" />
            )}
            Live Stream {wsState === "connected" ? "Connected" : "Reconnecting"}
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-2.5">
        {/* Date & Time */}
        <div className="hidden sm:flex items-center gap-1.5 rounded-md border border-[#1F2733] bg-[#11161D] px-2.5 py-1.5 text-[12px] text-slate-300 font-mono tabular-nums">
          <Clock className="h-3.5 w-3.5 text-cyan-400" />
          <span>
            {now.toLocaleDateString([], { month: "short", day: "2-digit" })}{" "}
            {now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
          </span>
        </div>

        {/* Manual Sync */}
        <button
          type="button"
          onClick={onRefresh}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[13px] font-medium text-slate-200 hover:border-cyan-500/45 hover:text-white disabled:opacity-50"
          title="Refresh factory telemetry and workflows"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin text-cyan-400" : ""}`} />
          <span className="hidden sm:inline">Refresh</span>
        </button>

        {/* Operational Attention Menu */}
        <div className="relative">
          <button
            type="button"
            onClick={() => setNotifOpen((prev) => !prev)}
            className="relative rounded-md border border-[#273244] bg-[#161D27] p-2 text-slate-200 hover:border-cyan-500/45 hover:text-white"
            aria-label="Operational attention notifications"
          >
            <Bell className="h-4 w-4" />
            {totalNotifications > 0 && (
              <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white font-mono">
                {totalNotifications > 99 ? "99+" : totalNotifications}
              </span>
            )}
          </button>

          {notifOpen && (
            <div className="absolute right-0 mt-2 w-72 rounded-lg border border-[#2B3647] bg-[#11161D] p-3.5 shadow-2xl z-50 text-[13px]">
              <div className="flex items-center justify-between border-b border-[#1F2733] pb-2">
                <span className="font-semibold text-slate-100">Needs Operator Attention</span>
                <span className="font-mono text-[12px] text-slate-400">
                  {totalNotifications} total
                </span>
              </div>
              <div className="mt-2.5 space-y-2">
                <button
                  type="button"
                  onClick={() => {
                    onNavigate("approvals");
                    setNotifOpen(false);
                  }}
                  className="flex w-full items-center justify-between rounded-md border border-[#1F2733] bg-[#161D27] px-3 py-2 text-left hover:border-amber-500/45"
                >
                  <span className="flex items-center gap-2 text-slate-200">
                    <ShieldAlert className="h-4 w-4 text-amber-400" />
                    Pending Approvals
                  </span>
                  <span className="font-mono font-semibold text-amber-300">
                    {pendingApprovalsCount}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onNavigate("alerts");
                    setNotifOpen(false);
                  }}
                  className="flex w-full items-center justify-between rounded-md border border-[#1F2733] bg-[#161D27] px-3 py-2 text-left hover:border-rose-500/45"
                >
                  <span className="text-slate-200">Active Incidents</span>
                  <span className="font-mono font-semibold text-rose-300">
                    {activeAlertsCount}
                  </span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
