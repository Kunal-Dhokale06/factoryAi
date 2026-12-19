import React from "react";
import {
  Activity,
  AlertOctagon,
  Bot,
  Box,
  ChevronLeft,
  ChevronRight,
  Cpu,
  GitBranch,
  LayoutDashboard,
  Settings,
  ShieldCheck,
  Wrench,
  X,
} from "lucide-react";
import type { NavPageId } from "../types/factory";

interface NavItem {
  id: NavPageId;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: number;
}

interface SidebarProps {
  activePage: NavPageId;
  onSelectPage: (page: NavPageId) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  pendingApprovalsCount: number;
  activeAlertsCount: number;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activePage,
  onSelectPage,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
  pendingApprovalsCount,
  activeAlertsCount,
}) => {
  const navItems: NavItem[] = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "monitoring", label: "Live Monitoring", icon: Activity },
    { id: "agents", label: "AI Agent Center", icon: Bot },
    { id: "workflows", label: "Workflow Monitor", icon: GitBranch },
    { id: "predictive", label: "Predictive Maintenance", icon: Wrench },
    {
      id: "alerts",
      label: "Alerts & Incidents",
      icon: AlertOctagon,
      badge: activeAlertsCount > 0 ? activeAlertsCount : undefined,
    },
    {
      id: "approvals",
      label: "Approval Center",
      icon: ShieldCheck,
      badge: pendingApprovalsCount > 0 ? pendingApprovalsCount : undefined,
    },
    { id: "twin", label: "Digital Twin", icon: Box },
    { id: "settings", label: "Settings", icon: Settings },
  ];

  const handleNav = (id: NavPageId) => {
    onSelectPage(id);
    onCloseMobile();
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/65 lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 flex flex-col border-r border-[#1F2733] bg-[#0E131A] transition-all duration-200 lg:static lg:translate-x-0 lg:shrink-0 ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        } ${collapsed ? "lg:w-[74px]" : "w-64"}`}
      >
        {/* Brand Header */}
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-[#1F2733] px-3.5">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-cyan-500/35 bg-cyan-500/12 text-cyan-300">
              <Cpu className="h-4 w-4" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <p className="text-[15px] font-semibold tracking-tight text-slate-50 truncate">
                  FactoryMind AI
                </p>
                <p className="text-[11px] font-medium text-teal-400/90 truncate">
                  Operations Console
                </p>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded p-1 text-slate-400 hover:bg-[#171D26] hover:text-slate-100 lg:hidden"
            aria-label="Close navigation menu"
          >
            <X className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={onToggleCollapse}
            className="hidden lg:flex rounded p-1.5 text-slate-400 hover:bg-[#171D26] hover:text-slate-100"
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4" />
            ) : (
              <ChevronLeft className="h-4 w-4" />
            )}
          </button>
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 space-y-1 overflow-y-auto px-2.5 py-3" aria-label="Sidebar">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activePage === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNav(item.id)}
                title={collapsed ? item.label : undefined}
                aria-current={active ? "page" : undefined}
                className={`group flex w-full items-center justify-between rounded-md px-3 py-2.5 text-[14px] font-medium transition-colors ${
                  active
                    ? "border border-cyan-500/35 bg-cyan-500/12 text-cyan-200"
                    : "border border-transparent text-slate-400 hover:bg-[#161D27] hover:text-slate-100"
                }`}
              >
                <span className="flex items-center gap-3 min-w-0">
                  <Icon
                    className={`h-4 w-4 shrink-0 ${
                      active ? "text-cyan-300" : "text-slate-400 group-hover:text-slate-200"
                    }`}
                  />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </span>
                {!collapsed && item.badge !== undefined && (
                  <span
                    className={`ml-2 rounded-full px-2 py-0.5 text-[11px] font-semibold font-mono tabular-nums ${
                      item.id === "approvals"
                        ? "bg-amber-500/20 text-amber-200 border border-amber-500/35"
                        : "bg-rose-500/20 text-rose-200 border border-rose-500/35"
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Safe Mode Footer */}
        {!collapsed && (
          <div className="shrink-0 border-t border-[#1F2733] px-4 py-3 text-[12px] text-slate-400">
            <div className="flex items-center justify-between">
              <span className="font-medium text-slate-300">Simulation Mode</span>
              <span className="rounded bg-emerald-500/12 px-2 py-0.5 text-[11px] font-semibold text-emerald-300 border border-emerald-500/30">
                Safe
              </span>
            </div>
            <p className="mt-1 text-[12px] text-slate-500">
              Human approval required for critical actions
            </p>
          </div>
        )}
      </aside>
    </>
  );
};
