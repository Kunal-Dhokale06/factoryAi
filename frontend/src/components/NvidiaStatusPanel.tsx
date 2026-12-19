import React, { useState } from "react";
import { Cpu, RefreshCw, Sparkles } from "lucide-react";
import type { NemotronReasoningOutput, NvidiaStatusResponse } from "../types/factory";
import { StatusBadge } from "./StatusBadge";

interface NvidiaStatusPanelProps {
  status: NvidiaStatusResponse | null;
  lastInference: NemotronReasoningOutput | null;
  lastInferenceError: string | null;
  onProbe: () => Promise<void>;
  compact?: boolean;
}

export const NvidiaStatusPanel: React.FC<NvidiaStatusPanelProps> = ({
  status,
  lastInference,
  lastInferenceError,
  onProbe,
  compact = false,
}) => {
  const [probing, setProbing] = useState(false);

  const handleProbe = async () => {
    setProbing(true);
    try {
      await onProbe();
    } finally {
      setProbing(false);
    }
  };

  if (!status) {
    return (
      <div className="rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
            <Cpu className="h-4 w-4 text-cyan-400" />
            <span>NVIDIA AI Infrastructure</span>
          </div>
          <StatusBadge value="unavailable" tone="slate" />
        </div>
        <p className="mt-2 text-xs text-slate-400">
          NVIDIA status endpoint is unavailable. Check backend connection.
        </p>
      </div>
    );
  }

  const connectivity = status.nim_connectivity;
  const connected = connectivity?.connected === true;

  return (
    <div className="rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="rounded border border-cyan-500/25 bg-cyan-500/10 p-1.5 text-cyan-400">
            <Cpu className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              NVIDIA NIM Status
            </h3>
            <p className="text-[11px] text-slate-400 font-mono truncate max-w-[260px]">
              {status.nim_model}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <StatusBadge
            value={connected ? "connected" : connectivity?.status || "unconfigured"}
            tone={connected ? "emerald" : status.api_key_configured ? "amber" : "slate"}
          />
          <button
            type="button"
            onClick={() => void handleProbe()}
            disabled={probing}
            className="inline-flex items-center gap-1 rounded border border-[#2B3647] bg-[#171D26] px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:border-cyan-500/40 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${probing ? "animate-spin text-cyan-400" : ""}`} />
            {probing ? "Checking..." : "Test NIM"}
          </button>
        </div>
      </div>

      <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
        <div className="rounded border border-[#1F2733] bg-[#0B0F14] px-3 py-2">
          <p className="text-[10px] uppercase tracking-wider text-slate-500">NVIDIA AI</p>
          <p className={`mt-0.5 font-mono font-semibold ${status.nvidia_ai_enabled ? "text-emerald-400" : "text-slate-400"}`}>
            {status.nvidia_ai_enabled ? "Enabled" : "Disabled"}
          </p>
        </div>
        <div className="rounded border border-[#1F2733] bg-[#0B0F14] px-3 py-2">
          <p className="text-[10px] uppercase tracking-wider text-slate-500">API Key</p>
          <p className={`mt-0.5 font-mono font-semibold ${status.api_key_configured ? "text-emerald-400" : "text-amber-400"}`}>
            {status.api_key_configured ? "Configured" : "Not Configured"}
          </p>
        </div>
        <div className="rounded border border-[#1F2733] bg-[#0B0F14] px-3 py-2">
          <p className="text-[10px] uppercase tracking-wider text-slate-500">NIM Connectivity</p>
          <p className={`mt-0.5 font-mono font-semibold ${connected ? "text-emerald-400" : "text-slate-300"}`}>
            {connected ? "Connected" : connectivity?.status || "Unverified"}
          </p>
        </div>
        <div className="rounded border border-[#1F2733] bg-[#0B0F14] px-3 py-2">
          <p className="text-[10px] uppercase tracking-wider text-slate-500">Last Inference</p>
          <p className="mt-0.5 font-mono font-semibold text-slate-200 truncate">
            {lastInference
              ? `${lastInference.latency_ms ?? "-"} ms`
              : lastInferenceError
                ? "Error"
                : "Not run yet"}
          </p>
        </div>
      </div>

      {!compact && (
        <div className="mt-3 space-y-2 text-xs">
          <p className="text-[11px] text-slate-400">
            Endpoint: <span className="font-mono text-slate-300">{status.base_url}</span> ·{" "}
            Detail: <span className="text-slate-300">{connectivity?.detail}</span>
          </p>
          {lastInferenceError && (
            <div className="rounded border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-rose-300">
              Last inference check failed: {lastInferenceError}
            </div>
          )}
          {lastInference && (
            <div className="rounded border border-cyan-500/20 bg-[#0B0F14] p-3">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold text-cyan-300">
                <Sparkles className="h-3.5 w-3.5" />
                <span>Latest Nemotron Advisory Check ({lastInference.model})</span>
              </div>
              <p className="mt-1 text-slate-300 leading-relaxed">
                {lastInference.situation_summary}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
