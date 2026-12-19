import { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, X } from "lucide-react";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { useFactoryData } from "./hooks/useFactoryData";
import { AgentCenterPage } from "./pages/AgentCenterPage";
import { AlertsPage } from "./pages/AlertsPage";
import { ApprovalCenterPage } from "./pages/ApprovalCenterPage";
import { DigitalTwinPage } from "./pages/DigitalTwinPage";
import { LiveMonitoringPage } from "./pages/LiveMonitoringPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PredictiveMaintenancePage } from "./pages/PredictiveMaintenancePage";
import { SettingsPage } from "./pages/SettingsPage";
import { WorkflowMonitorPage } from "./pages/WorkflowMonitorPage";
import type { NavPageId } from "./types/factory";

const PAGE_TITLES: Record<NavPageId, string> = {
  overview: "Factory Overview",
  monitoring: "Live Machine Monitoring",
  agents: "AI Agent Center",
  workflows: "Workflow Orchestration Monitor",
  predictive: "Predictive Maintenance",
  alerts: "Alerts & Incidents",
  approvals: "Human Approval Center",
  twin: "Digital Twin Floor Topology",
  settings: "System & NVIDIA Integration Settings",
};

export function App() {
  const [activePage, setActivePage] = useState<NavPageId>("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const data = useFactoryData();

  const activeAlertsCount = useMemo(
    () => data.findings.filter((f) => f.status === "active").length,
    [data.findings],
  );

  return (
    <div className="flex min-h-screen lg:h-screen lg:overflow-hidden bg-[#0B0F14] text-slate-100">
      <Sidebar
        activePage={activePage}
        onSelectPage={setActivePage}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        pendingApprovalsCount={data.pendingApprovals.length}
        activeAlertsCount={activeAlertsCount}
      />

      <div className="flex flex-1 flex-col min-w-0 lg:h-screen lg:overflow-hidden">
        <TopBar
          pageTitle={PAGE_TITLES[activePage]}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          health={data.health}
          simulationStatus={data.simulationStatus}
          wsState={data.wsState}
          pendingApprovalsCount={data.pendingApprovals.length}
          activeAlertsCount={activeAlertsCount}
          refreshing={data.refreshing}
          onRefresh={() => void data.refreshAll(false)}
          onNavigate={setActivePage}
        />

        <main className="flex-1 min-h-0 flex flex-col gap-3 overflow-y-auto lg:overflow-hidden px-4 py-3.5 sm:px-5 max-w-[1680px] w-full mx-auto">
          {data.backendError && (
            <div className="shrink-0 flex items-center justify-between gap-3 rounded-lg border border-rose-500/40 bg-rose-950/25 px-4 py-2.5 text-[13px] text-rose-200">
              <div className="flex items-center gap-2.5">
                <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
                <span>{data.backendError}</span>
              </div>
              <button
                type="button"
                onClick={() => void data.refreshAll(false)}
                className="rounded-md border border-rose-500/40 bg-rose-500/15 px-3 py-1 font-medium text-rose-200 hover:bg-rose-500/25"
              >
                Retry
              </button>
            </div>
          )}

          {data.actionBanner && (
            <div
              className={`shrink-0 flex items-center justify-between gap-3 rounded-lg border px-4 py-2 text-[13px] ${
                data.actionBanner.type === "success"
                  ? "border-emerald-500/40 bg-emerald-950/25 text-emerald-200"
                  : "border-rose-500/40 bg-rose-950/25 text-rose-200"
              }`}
            >
              <div className="flex items-center gap-2">
                {data.actionBanner.type === "success" ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                ) : (
                  <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
                )}
                <span>{data.actionBanner.text}</span>
              </div>
              <button
                type="button"
                onClick={data.clearBanner}
                className="rounded p-1 hover:bg-white/10"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {activePage === "overview" && (
            <OverviewPage
              loading={data.loading}
              machines={data.machines}
              events={data.events}
              findings={data.findings}
              assessments={data.assessments}
              recommendations={data.recommendations}
              decisions={data.decisions}
              workflows={data.workflows}
              pendingApprovals={data.pendingApprovals}
              agentMessages={data.agentMessages}
              liveSeriesByMachine={data.liveSeriesByMachine}
              simulationStatus={data.simulationStatus}
              monitoringStatus={data.monitoringStatus}
              predictiveStatus={data.predictiveStatus}
              decisionStatus={data.decisionStatus}
              orchestrationStatus={data.orchestrationStatus}
              nvidiaStatus={data.nvidiaStatus}
              lastInferenceResult={data.lastInferenceResult}
              lastInferenceError={data.lastInferenceError}
              onProbeNvidia={data.runLiveNvidiaCheck}
              onNavigate={setActivePage}
              onRunAction={data.runAction}
              onRefresh={() => data.refreshAll(false)}
            />
          )}

          {activePage === "monitoring" && (
            <LiveMonitoringPage
              machines={data.machines}
              events={data.events}
              liveSeriesByMachine={data.liveSeriesByMachine}
              simulationStatus={data.simulationStatus}
              onRunAction={data.runAction}
              onRefresh={() => data.refreshAll(false)}
            />
          )}

          {activePage === "agents" && (
            <AgentCenterPage
              loading={data.loading}
              backendError={data.backendError}
              wsState={data.wsState}
              machines={data.machines}
              findings={data.findings}
              assessments={data.assessments}
              recommendations={data.recommendations}
              decisions={data.decisions}
              workflows={data.workflows}
              pendingApprovals={data.pendingApprovals}
              monitoringStatus={data.monitoringStatus}
              monitoringStats={data.monitoringStats}
              predictiveStatus={data.predictiveStatus}
              predictiveStats={data.predictiveStats}
              decisionStatus={data.decisionStatus}
              decisionStats={data.decisionStats}
              orchestrationStatus={data.orchestrationStatus}
              orchestrationStats={data.orchestrationStats}
              agentMessages={data.agentMessages}
              onRunAction={data.runAction}
              onRefresh={() => data.refreshAll(false)}
              onNavigate={setActivePage}
            />
          )}

          {activePage === "workflows" && (
            <WorkflowMonitorPage
              workflows={data.workflows}
              decisions={data.decisions}
              machines={data.machines}
              onRunAction={data.runAction}
              onRefresh={data.refreshWorkflowAndApprovals}
            />
          )}

          {activePage === "predictive" && (
            <PredictiveMaintenancePage
              machines={data.machines}
              assessments={data.assessments}
              recommendations={data.recommendations}
              onRunAction={data.runAction}
              onRefresh={() => data.refreshAll(false)}
            />
          )}

          {activePage === "alerts" && (
            <AlertsPage
              machines={data.machines}
              events={data.events}
              findings={data.findings}
            />
          )}

          {activePage === "approvals" && (
            <ApprovalCenterPage
              pendingApprovals={data.pendingApprovals}
              workflows={data.workflows}
              decisions={data.decisions}
              onRunAction={data.runAction}
              onRefreshApprovals={data.refreshWorkflowAndApprovals}
            />
          )}

          {activePage === "twin" && (
            <DigitalTwinPage
              twinStatus={data.twinStatus}
              twinScene={data.twinScene}
              twinMachines={data.twinMachines}
              fallbackMachines={data.machines}
              onSyncUsd={data.syncDigitalTwin}
              onRunAction={data.runAction}
            />
          )}

          {activePage === "settings" && (
            <SettingsPage
              health={data.health}
              wsState={data.wsState}
              machines={data.machines}
              monitoringStatus={data.monitoringStatus}
              predictiveStatus={data.predictiveStatus}
              decisionStatus={data.decisionStatus}
              orchestrationStatus={data.orchestrationStatus}
              decisionRules={data.decisionRules}
              nvidiaStatus={data.nvidiaStatus}
              lastInferenceResult={data.lastInferenceResult}
              lastInferenceError={data.lastInferenceError}
              onProbeNvidia={data.runLiveNvidiaCheck}
            />
          )}
        </main>
      </div>
    </div>
  );
}
export default App;
