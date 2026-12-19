import React, { useEffect } from "react";
import { X } from "lucide-react";

interface DetailModalProps {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: React.ReactNode;
  maxWidthClass?: string;
}

export const DetailModal: React.FC<DetailModalProps> = ({
  open,
  title,
  subtitle,
  onClose,
  children,
  maxWidthClass = "max-w-3xl",
}) => {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div
        className={`flex max-h-[88vh] w-full ${maxWidthClass} flex-col rounded-lg border border-[#273244] bg-[#11161D] shadow-2xl`}
      >
        <div className="flex items-start justify-between gap-3 border-b border-[#1F2733] px-5 py-3.5">
          <div className="min-w-0">
            <h3 className="text-[17px] font-semibold text-slate-100 truncate">{title}</h3>
            {subtitle && <p className="mt-0.5 text-[13px] text-slate-400 truncate">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-slate-400 hover:bg-[#1A222E] hover:text-slate-100"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  );
};
