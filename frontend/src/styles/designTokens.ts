/**
 * Unified Enterprise Industrial Control-Room Design Tokens.
 * Shared across all 9 FactoryMind AI views for consistent hierarchy, spacing, and contrast.
 */

export const DESIGN_TOKENS = {
  surface: {
    canvas: "bg-[#0B0F14]",
    shell: "bg-[#0E131A]",
    card: "bg-[#11161D] border border-[#1F2733] rounded-lg",
    elevated: "bg-[#151C26] border border-[#273244] rounded-lg",
    inset: "bg-[#0B0F14] border border-[#1F2733] rounded-md",
  },
  typography: {
    pageTitle: "text-[24px] leading-[1.2] font-semibold tracking-tight text-slate-50",
    sectionHeading: "text-[17px] leading-[1.3] font-semibold tracking-tight text-slate-100",
    cardHeading: "text-[16px] leading-[1.35] font-semibold text-slate-100",
    kpiValue: "text-[24px] leading-[1.15] font-semibold tracking-tight text-slate-50 tabular-nums",
    body: "text-[14px] leading-[1.5] text-slate-200",
    secondary: "text-[13px] leading-[1.4] text-slate-400",
    meta: "text-[12px] leading-[1.35] text-slate-400",
  },
  button: {
    primary:
      "inline-flex items-center justify-center gap-1.5 rounded-md border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-2 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25 transition-colors disabled:opacity-45 disabled:cursor-not-allowed",
    secondary:
      "inline-flex items-center justify-center gap-1.5 rounded-md border border-[#2B3647] bg-[#161D27] px-3.5 py-2 text-[13px] font-medium text-slate-200 hover:border-cyan-500/40 hover:text-white transition-colors disabled:opacity-45 disabled:cursor-not-allowed",
    approve:
      "inline-flex items-center justify-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-600 px-3.5 py-2 text-[13px] font-semibold text-white hover:bg-emerald-500 transition-colors disabled:opacity-45 disabled:cursor-not-allowed",
    danger:
      "inline-flex items-center justify-center gap-1.5 rounded-md border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-[13px] font-medium text-rose-200 hover:bg-rose-500/25 transition-colors disabled:opacity-45 disabled:cursor-not-allowed",
  },
} as const;
