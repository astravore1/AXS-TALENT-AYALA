"use client"

import { useState } from "react"
import { Building2, BarChart3, GraduationCap, FileText, Calculator, ChevronDown, Hexagon, RotateCcw } from "lucide-react"
import { cn } from "@/lib/utils"
import type { Candidate } from "@/lib/types"

export type ViewKey = "pipeline" | "analytics" | "academic"

const TABS: { key: ViewKey; label: string; shortLabel: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "pipeline",  label: "Corporate L&D Pipeline",       shortLabel: "L&D Pipeline",        icon: Building2    },
  { key: "analytics", label: "Deep Talent Analytics",        shortLabel: "Analytics",            icon: BarChart3    },
  { key: "academic",  label: "Academic Curriculum Alignment", shortLabel: "Curriculum Alignment", icon: GraduationCap },
]

export function TopNav({
  activeView,
  onViewChange,
  candidates,
  selectedCandidateId,
  onSelectCandidate,
  onRegister,
  onOpenRoi,
  onReset,
}: {
  activeView: ViewKey
  onViewChange: (v: ViewKey) => void
  candidates: Candidate[]
  selectedCandidateId: string | null
  onSelectCandidate: (id: string) => void
  onRegister: () => void
  onOpenRoi: () => void
  onReset: () => void
}) {
  const [resetting, setResetting] = useState(false)

  const handleReset = async () => {
    const ok = window.confirm(
      "⚠️ Reset Simulation?\n\nThis will restore ALL candidates to their original seed state and clear all accomplished pathways, readiness scores, and overrides.\n\nContinue?"
    )
    if (!ok) return
    setResetting(true)
    await onReset()
    setResetting(false)
  }

  return (
    <header className="sticky top-0 z-40 bg-navy text-navy-foreground shadow-lg">
      <div className="mx-auto max-w-[1600px] px-4">

        {/* ── Row 1: Brand + Action buttons ── */}
        <div className="flex h-14 items-center justify-between gap-4">

          {/* Brand */}
          <div className="flex shrink-0 items-center gap-3">
            <span className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 to-indigo-600 shadow-md">
              <Hexagon className="size-5 text-white" fill="currentColor" />
            </span>
            <div className="leading-tight">
              <p className="font-display text-sm font-bold tracking-tight text-white">
                AXIS <span className="font-medium text-slate-300">Enterprise Talent Intelligence</span>
              </p>
              <span className="mt-0.5 inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                <span className="relative flex size-1.5">
                  <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400 opacity-75" />
                  <span className="relative inline-flex size-1.5 rounded-full bg-emerald-400" />
                </span>
                AI Multi-Agent Ready
              </span>
            </div>
          </div>

          {/* Right actions */}
          <div className="flex shrink-0 items-center gap-2">
            <button
              onClick={onRegister}
              className="flex items-center gap-2 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 py-2 text-xs font-semibold text-white shadow-md transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lg active:scale-95"
            >
              <FileText className="size-4" />
              <span className="hidden lg:inline">Register Talent</span>
              <span className="lg:hidden">Register</span>
            </button>

            <div className="relative">
              <select
                value={selectedCandidateId ?? ""}
                onChange={(e) => onSelectCandidate(e.target.value)}
                className="appearance-none rounded-lg border border-slate-700 bg-slate-800 py-2 pl-3 pr-8 text-xs font-medium text-slate-200 outline-none transition-colors hover:border-slate-600 focus:border-indigo-500 max-w-[160px] xl:max-w-[220px]"
                aria-label="Select candidate"
              >
                {candidates.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} - {c.targetRole}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute right-2 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
            </div>

            <button
              onClick={onOpenRoi}
              className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-semibold text-slate-200 transition-all duration-200 hover:border-slate-600 hover:bg-slate-700 active:scale-95"
            >
              <Calculator className="size-4 text-emerald-400" />
              <span className="hidden lg:inline">Financial ROI</span>
            </button>

            <button
              onClick={handleReset}
              disabled={resetting}
              title="Reset all candidates to original simulation state"
              className={cn(
                "flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition-all duration-200 active:scale-95",
                resetting
                  ? "cursor-not-allowed border-orange-800 bg-orange-950/60 text-orange-400"
                  : "border-red-800/60 bg-red-950/60 text-red-400 hover:border-red-600 hover:bg-red-900/60 hover:text-red-300",
              )}
            >
              <RotateCcw className={cn("size-4", resetting && "animate-spin")} />
              <span className="hidden lg:inline">{resetting ? "Resetting…" : "Reset Sim"}</span>
            </button>
          </div>
        </div>

        {/* ── Row 2: Tab navigation (full width, no competition) ── */}
        <div className="flex border-t border-slate-800">
          {TABS.map((tab) => {
            const Icon = tab.icon
            const active = activeView === tab.key
            return (
              <button
                key={tab.key}
                onClick={() => onViewChange(tab.key)}
                className={cn(
                  "flex flex-1 items-center justify-center gap-2 whitespace-nowrap px-4 py-2.5 text-xs font-semibold transition-all duration-200",
                  active
                    ? "border-b-2 border-indigo-500 bg-slate-800/50 text-white"
                    : "border-b-2 border-transparent text-slate-400 hover:bg-slate-800/30 hover:text-slate-200",
                )}
              >
                <Icon className="size-4 shrink-0" />
                {/* Full label on large screens, short label on medium, icon-only on small */}
                <span className="hidden md:hidden lg:inline">{tab.label}</span>
                <span className="hidden md:inline lg:hidden">{tab.shortLabel}</span>
              </button>
            )
          })}
        </div>

      </div>
    </header>
  )
}
