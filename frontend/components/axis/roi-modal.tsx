"use client"

import { useState } from "react"
import { Calculator, ChevronDown, RotateCcw, Save, TrendingUp } from "lucide-react"
import { cn } from "@/lib/utils"
import type { Candidate, ROIMetrics } from "@/lib/types"
import { Modal } from "./modal"
import { DEFAULT_ROI } from "@/lib/data"

const peso = (n: number) => `₱${n.toLocaleString("en-PH")}`

export function RoiModal({
  open,
  onClose,
  candidates,
}: {
  open: boolean
  onClose: () => void
  candidates: Candidate[]
}) {
  const [roi, setRoi] = useState<ROIMetrics>(DEFAULT_ROI)
  const [showAssumptions, setShowAssumptions] = useState(false)

  const grossSavings = (candidates || []).reduce((sum, c) => sum + (c?.savings || 150000), 0)
  const platformCost = roi.platformCost
  const netSavings = grossSavings - platformCost
  const netRoi = Math.round((netSavings / platformCost) * 100)

  const update = (key: keyof ROIMetrics, value: number) => setRoi({ ...roi, [key]: value })

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Enterprise Financial ROI & Savings Ledger"
      subtitle="Redeployment economics vs. external hiring"
      icon={<Calculator className="size-5" />}
      size="lg"
      footer={
        <button
          onClick={onClose}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-slate-800 active:scale-95"
        >
          Close
        </button>
      }
    >
      {/* Summary card */}
      <div className="grid grid-cols-2 gap-3 rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-700 p-4 text-white lg:grid-cols-4">
        <SummaryStat label="Gross Savings" value={peso(grossSavings)} />
        <SummaryStat label="Platform Cost" value={`-${peso(platformCost)}`} muted />
        <SummaryStat label="Net Savings" value={peso(netSavings)} highlight />
        <SummaryStat label="Net ROI" value={`${netRoi}%`} highlight icon />
      </div>

      {/* Assumptions calculator */}
      <div className="mt-4 rounded-xl border border-border">
        <button
          onClick={() => setShowAssumptions((s) => !s)}
          className="flex w-full items-center justify-between px-4 py-3 text-sm font-semibold text-foreground"
        >
          <span className="flex items-center gap-2">
            <Calculator className="size-4 text-indigo-600" />
            Cost Assumptions Calculator
          </span>
          <ChevronDown className={cn("size-4 transition-transform duration-200", showAssumptions && "rotate-180")} />
        </button>
        {showAssumptions && (
          <div className="animate-fade-in border-t border-border p-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <NumberField
                label="Cost per Redeployment"
                value={roi.costPerRedeployment}
                onChange={(v) => update("costPerRedeployment", v)}
              />
              <NumberField label="Hours per Module" value={roi.hoursPerModule} onChange={(v) => update("hoursPerModule", v)} />
              <NumberField label="Hourly Rate" value={roi.hourlyRate} onChange={(v) => update("hourlyRate", v)} />
              <NumberField label="Platform Cost" value={roi.platformCost} onChange={(v) => update("platformCost", v)} />
            </div>
            <div className="mt-3 flex gap-2">
              <button className="flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95">
                <Save className="size-3.5" />
                Save Assumptions
              </button>
              <button
                onClick={() => setRoi(DEFAULT_ROI)}
                className="flex items-center gap-1.5 rounded-lg border border-border bg-background px-3.5 py-2 text-xs font-semibold text-foreground transition-all duration-200 hover:bg-muted active:scale-95"
              >
                <RotateCcw className="size-3.5" />
                Restore Defaults
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Attribution table */}
      <div className="mt-4">
        <p className="mb-2 text-sm font-semibold text-foreground">Candidate Financial Attribution</p>
        <div className="overflow-hidden rounded-xl border border-border">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-muted/60 text-left text-[11px] uppercase tracking-wide text-muted-foreground">
                <th className="px-3 py-2 font-semibold">Candidate</th>
                <th className="px-3 py-2 font-semibold">Role</th>
                <th className="px-3 py-2 text-right font-semibold">Savings Attributed</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {candidates.map((c) => (
                <tr key={c.id} className="transition-colors hover:bg-muted/30">
                  <td className="px-3 py-2.5 font-medium text-foreground">{c.name}</td>
                  <td className="px-3 py-2.5 text-xs text-muted-foreground">{c.targetRole}</td>
                  <td className="px-3 py-2.5 text-right font-semibold text-emerald-600">{peso(c.savings)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Modal>
  )
}

function SummaryStat({
  label,
  value,
  highlight,
  muted,
  icon,
}: {
  label: string
  value: string
  highlight?: boolean
  muted?: boolean
  icon?: boolean
}) {
  return (
    <div
      className={cn(
        "rounded-xl px-3 py-2.5",
        highlight ? "bg-white/15 backdrop-blur" : "bg-white/5",
      )}
    >
      <p className={cn("text-[11px] font-medium", muted ? "text-blue-200" : "text-blue-100")}>{label}</p>
      <p className="mt-0.5 flex items-center gap-1 font-display text-xl font-bold text-white">
        {icon && <TrendingUp className="size-4 text-emerald-300" />}
        {value}
      </p>
    </div>
  )
}

function NumberField({
  label,
  value,
  onChange,
}: {
  label: string
  value: number
  onChange: (v: number) => void
}) {
  return (
    <div>
      <label className="mb-1 block text-xs font-semibold text-foreground">{label}</label>
      <div className="flex items-center rounded-lg border border-border bg-card px-3 focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/20">
        <span className="text-sm text-muted-foreground">₱</span>
        <input
          type="number"
          value={value}
          onChange={(e) => onChange(Number(e.target.value) || 0)}
          className="w-full bg-transparent px-2 py-2 text-sm outline-none"
        />
      </div>
    </div>
  )
}
