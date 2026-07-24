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
    <header className="sticky top-0 z-40 bg-card text-foreground shadow-sm border-b border-border">
      <div className="mx-auto max-w-[1600px] px-4">

        {/* ── Row 1: Brand + Action buttons ── */}
        <div className="flex h-14 items-center justify-between gap-4">

          {/* Brand */}
          <div className="flex shrink-0 items-center gap-3">
            <span className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#F04438] to-[#D92D20] text-white shadow-md shadow-red-500/20">
              <Hexagon className="size-5 text-white" fill="currentColor" />
            </span>
            <div className="leading-tight">
              <p className="font-display text-sm font-bold tracking-tight text-slate-900">
                AXIS <span className="font-bold text-[#F04438]">Ayala Talent Intelligence</span>
              </p>
              <span className="mt-0.5 inline-flex items-center gap-1.5 rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-semibold text-[#D92D20] border border-red-200">
                <span className="relative flex size-1.5">
                  <span className="absolute inline-flex size-full animate-ping rounded-full bg-red-500 opacity-75" />
                  <span className="relative inline-flex size-1.5 rounded-full bg-red-600" />
                </span>
                AI Multi-Agent Ready
              </span>
            </div>
          </div>

          {/* Right actions */}
          <div className="flex shrink-0 items-center gap-2">
            <button
              onClick={onRegister}
              className="flex items-center gap-2 rounded-lg bg-gradient-to-r from-[#F04438] to-[#E53935] px-3 py-2 text-xs font-bold text-white shadow-md shadow-red-500/20 transition-all duration-200 hover:-translate-y-0.5 hover:from-[#D92D20] hover:to-[#C92A2A] hover:shadow-lg active:scale-95"
            >
              <FileText className="size-4" />
              <span className="hidden lg:inline">Register Talent</span>
              <span className="lg:hidden">Register</span>
            </button>

            <div className="relative">
              <select
                value={selectedCandidateId ?? ""}
                onChange={(e) => onSelectCandidate(e.target.value)}
                className="appearance-none rounded-lg border border-border bg-slate-50 py-2 pl-3 pr-8 text-xs font-medium text-slate-800 outline-none transition-colors hover:bg-slate-100 hover:border-slate-300 focus:border-red-500 max-w-[160px] xl:max-w-[220px]"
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
              className="flex items-center gap-2 rounded-lg border border-border bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 transition-all duration-200 hover:bg-slate-100 hover:border-slate-300 active:scale-95"
            >
              <Calculator className="size-4 text-[#F04438]" />
              <span className="hidden lg:inline">Financial ROI</span>
            </button>

            <button
              onClick={handleReset}
              disabled={resetting}
              title="Reset all candidates to original simulation state"
              className={cn(
                "flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition-all duration-200 active:scale-95",
                resetting
                  ? "cursor-not-allowed border-amber-300 bg-amber-50 text-amber-700"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:border-red-300 hover:bg-red-50 hover:text-red-700",
              )}
            >
              <RotateCcw className={cn("size-4", resetting && "animate-spin")} />
              <span className="hidden lg:inline">{resetting ? "Resetting…" : "Reset Sim"}</span>
            </button>
          </div>
        </div>

        {/* ── Row 2: Tab navigation ── */}
        <div className="flex border-t border-border/80">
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
                    ? "border-b-2 border-[#F04438] bg-red-50/50 text-[#D92D20] font-bold"
                    : "border-b-2 border-transparent text-slate-600 hover:bg-slate-50 hover:text-slate-900",
                )}
              >
                <Icon className={cn("size-4 shrink-0", active ? "text-[#F04438]" : "text-slate-400")} />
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
