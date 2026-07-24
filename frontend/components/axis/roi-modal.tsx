"use client"

import { useCallback, useEffect, useState } from "react"
import { Calculator, ChevronDown, RotateCcw, Save, TrendingUp, ShieldAlert, FileCheck2 } from "lucide-react"
import { cn } from "@/lib/utils"
import { Modal } from "./modal"
import {
  fetchLedger,
  saveLedgerSettings,
  resetLedgerSettings,
  type LedgerData,
  type LedgerRates,
  type LedgerCandidate,
} from "@/lib/data"

const peso = (n: number) => `₱${(n ?? 0).toLocaleString("en-PH", { maximumFractionDigits: 0 })}`

/**
 * ROUND 1.1 — this modal previously contained ZERO fetch calls.
 *
 * Gross savings was `candidates.reduce((sum, c) => sum + (c.savings || 150000))`
 * and the backend never returns a `savings` field, so the headline figure was
 * always PHP 150,000 x headcount — a number with no relationship to anything.
 *
 * It now renders build_ledger() output from GET /ld/ledger/explain, which
 * reconciles bottom-up (competency rows -> modules -> candidates -> total) and
 * separates ASSERTED (an admin pressed Bypass, nobody verified it) from
 * EVIDENCED (proved by the candidate's own records). Those stay on separate
 * lines on purpose: merging them would let an admin inflate the platform's own
 * ROI by clicking Bypass.
 */
export function RoiModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [ledger, setLedger] = useState<LedgerData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showAssumptions, setShowAssumptions] = useState(false)
  const [draft, setDraft] = useState<LedgerRates | null>(null)
  const [saving, setSaving] = useState(false)
  const [expanded, setExpanded] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    const data = await fetchLedger()
    if (!data) {
      setError("Could not load the ledger. Is the backend running?")
    } else {
      setLedger(data)
      setDraft(data.rates)
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    if (open) load()
  }, [open, load])

  const save = async () => {
    if (!draft) return
    setSaving(true)
    setError(null)
    const res = await saveLedgerSettings(draft)
    setSaving(false)
    if (!res.ok) {
      setError(res.detail)
      return
    }
    await load()
  }

  const restore = async () => {
    setSaving(true)
    setError(null)
    const res = await resetLedgerSettings()
    setSaving(false)
    if (!res.ok) {
      setError(res.detail)
      return
    }
    await load()
  }

  const t = ledger?.totals
  const assertedShare = t && t.training_php > 0 ? Math.round((t.asserted_php / t.training_php) * 100) : 0

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Enterprise Financial ROI & Savings Ledger"
      subtitle="Modelled avoided cost — not cash"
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
      {loading && <p className="py-8 text-center text-sm text-muted-foreground">Loading ledger…</p>}

      {error && <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-xs font-semibold text-red-700">⚠️ {error}</p>}

      {ledger && t && (
        <>
          <div className="grid grid-cols-2 gap-3 rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-700 p-4 text-white lg:grid-cols-4">
            <SummaryStat label="Gross Savings" value={peso(t.gross_savings_php)} />
            <SummaryStat label="Platform Cost" value={`-${peso(t.platform_cost_php)}`} muted />
            <SummaryStat label="Net Savings" value={peso(t.net_savings_php)} highlight />
            <SummaryStat label="Net ROI" value={`${t.roi_percentage}%`} highlight icon />
          </div>

          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <BasisCard
              tone="emerald"
              icon={<FileCheck2 className="size-4" />}
              label="Evidenced"
              amount={t.evidenced_php}
              count={t.evidenced_competencies}
              note="backed by transcripts, certifications or projects"
            />
            <BasisCard
              tone="amber"
              icon={<ShieldAlert className="size-4" />}
              label="Asserted"
              amount={t.asserted_php}
              count={t.asserted_competencies}
              note="an L&D admin pressed Bypass; nobody verified it"
            />
          </div>

          {assertedShare >= 50 && (
            <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800">
              {assertedShare}% of training savings is unverified assertion. Expect this to be challenged.
            </p>
          )}

          <p className="mt-3 text-[11px] leading-relaxed text-muted-foreground">
            Recruitment: {t.redeployed_count} redeployed × {peso(ledger.rates.recruitment_cost_php)} ={" "}
            {peso(t.recruitment_php)}. Training: {t.modules_completed} completed modules ×{" "}
            {peso(ledger.module_value_php)} ({ledger.rates.module_hours}h × {peso(ledger.rates.hourly_rate_php)}) ={" "}
            {peso(t.training_php)}, split across each module's competencies.
          </p>

          <div className="mt-4 overflow-hidden rounded-xl border border-border bg-card shadow-2xs">
            <button
              onClick={() => setShowAssumptions((s) => !s)}
              className="flex w-full items-center justify-between px-4 py-3 text-sm font-semibold text-foreground transition-colors hover:bg-muted/40"
            >
              <span className="flex items-center gap-2">
                <Calculator className="size-4 text-indigo-600" />
                Cost Assumptions
              </span>
              <ChevronDown className={cn("size-4 text-muted-foreground transition-transform duration-300", showAssumptions && "rotate-180")} />
            </button>
            <div
              className={cn(
                "grid transition-all duration-300 ease-in-out",
                showAssumptions ? "grid-rows-[1fr] opacity-100 border-t border-border" : "grid-rows-[0fr] opacity-0 pointer-events-none",
              )}
            >
              <div className="overflow-hidden p-4">
                {draft && (
                  <>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <NumberField
                        label="Cost per Redeployment"
                        value={draft.recruitment_cost_php}
                        onChange={(v) => setDraft({ ...draft, recruitment_cost_php: v })}
                      />
                      <NumberField
                        label="Hours per Module"
                        prefix=""
                        value={draft.module_hours}
                        onChange={(v) => setDraft({ ...draft, module_hours: v })}
                      />
                      <NumberField
                        label="Hourly Rate"
                        value={draft.hourly_rate_php}
                        onChange={(v) => setDraft({ ...draft, hourly_rate_php: v })}
                      />
                      <NumberField
                        label="Platform Cost (ROI denominator)"
                        value={draft.platform_cost_php}
                        onChange={(v) => setDraft({ ...draft, platform_cost_php: v })}
                      />
                    </div>
                    <div className="mt-3 flex gap-2">
                      <button
                        onClick={save}
                        disabled={saving}
                        className="flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95 disabled:opacity-60"
                      >
                        <Save className="size-3.5" />
                        {saving ? "Saving…" : "Save Assumptions"}
                      </button>
                      <button
                        onClick={restore}
                        disabled={saving}
                        className="flex items-center gap-1.5 rounded-lg border border-border bg-background px-3.5 py-2 text-xs font-semibold text-foreground transition-all duration-200 hover:bg-muted active:scale-95 disabled:opacity-60"
                      >
                        <RotateCcw className="size-3.5" />
                        Restore Defaults
                      </button>
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="mt-4">
            <p className="mb-2 text-sm font-semibold text-foreground">Candidate Financial Attribution</p>
            <div className="overflow-hidden rounded-xl border border-border shadow-2xs">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-muted/60 text-left text-[11px] uppercase tracking-wide text-muted-foreground border-b border-border">
                    <th className="px-3 py-2 font-semibold">Candidate</th>
                    <th className="px-3 py-2 font-semibold">Role</th>
                    <th className="px-3 py-2 text-center font-semibold">Modules</th>
                    <th className="px-3 py-2 text-right font-semibold">Attributed</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {ledger.candidates.map((c) => (
                    <CandidateRows
                      key={c.id}
                      c={c}
                      expanded={expanded === c.id}
                      onToggle={() => setExpanded(expanded === c.id ? null : c.id)}
                    />
                  ))}
                </tbody>
              </table>
            </div>
            {ledger.candidates.every((c) => c.total_php === 0) && (
              <p className="mt-2 text-xs text-muted-foreground">
                No completed modules and no redeployments yet, so nothing has been attributed. Bypass a module or
                deploy a candidate and this fills in.
              </p>
            )}
          </div>
        </>
      )}
    </Modal>
  )
}

function CandidateRows({
  c,
  expanded,
  onToggle,
}: {
  c: LedgerCandidate
  expanded: boolean
  onToggle: () => void
}) {
  return (
    <>
      <tr className="cursor-pointer transition-colors hover:bg-muted/30" onClick={onToggle}>
        <td className="px-3 py-2.5 font-medium text-foreground">
          <span className="flex items-center gap-1.5">
            <ChevronDown className={cn("size-3.5 text-muted-foreground transition-transform duration-300", expanded && "rotate-180")} />
            {c.name}
            {c.redeployed && (
              <span className="rounded-full bg-violet-100 px-1.5 py-0.5 text-[10px] font-bold text-violet-700">
                REDEPLOYED
              </span>
            )}
          </span>
        </td>
        <td className="px-3 py-2.5 text-xs text-muted-foreground">{c.role}</td>
        <td className="px-3 py-2.5 text-center text-xs text-muted-foreground">{c.modules_completed}</td>
        <td className="px-3 py-2.5 text-right font-semibold text-emerald-600">{peso(c.total_php)}</td>
      </tr>
      <tr className="border-none">
        <td colSpan={4} className="p-0 border-none">
          <div
            className={cn(
              "grid transition-all duration-300 ease-in-out",
              expanded ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0 pointer-events-none",
            )}
          >
            <div className="overflow-hidden bg-muted/20 px-4 py-3 border-t border-border/60">
              {c.recruitment_php > 0 && (
                <p className="mb-2 text-xs font-semibold text-emerald-700">
                  Recruitment avoided: <span className="font-bold">{peso(c.recruitment_php)}</span>
                </p>
              )}
              {c.modules.length === 0 && <p className="text-xs text-muted-foreground">No completed modules.</p>}
              {c.modules.map((m) => (
                <div key={m.week} className="mb-2 rounded-lg border border-border bg-card p-2.5 shadow-2xs">
                  <p className="text-xs font-semibold text-foreground">
                    Week {m.week} · {m.topic}{" "}
                    <span className="font-normal text-muted-foreground">
                      — {peso(m.module_value_php)} ÷ {m.competency_count}
                    </span>
                  </p>
                  <div className="mt-1.5 space-y-1">
                    {m.competencies.map((r) => (
                      <div key={r.competency} className="flex items-center justify-between text-[11px]">
                        <span className="flex items-center gap-1.5 text-muted-foreground">
                          <span
                            className={cn(
                              "rounded px-1.5 py-0.5 font-bold uppercase text-[9px]",
                              r.basis === "asserted" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-800",
                            )}
                          >
                            {r.basis}
                          </span>
                          {r.competency}
                        </span>
                        <span className="font-semibold text-foreground">{peso(r.value_php)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </td>
      </tr>
    </>
  )
}

function BasisCard({
  tone,
  icon,
  label,
  amount,
  count,
  note,
}: {
  tone: "emerald" | "amber"
  icon: React.ReactNode
  label: string
  amount: number
  count: number
  note: string
}) {
  const tones: Record<string, string> = {
    emerald: "border-emerald-200 bg-emerald-50/60 text-emerald-700",
    amber: "border-amber-200 bg-amber-50/60 text-amber-700",
  }
  return (
    <div className={cn("rounded-xl border p-3", tones[tone])}>
      <p className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide">
        {icon}
        {label}
      </p>
      <p className="mt-1 font-display text-xl font-bold text-foreground">{peso(amount)}</p>
      <p className="text-[11px] text-muted-foreground">
        {count} competenc{count === 1 ? "y" : "ies"} — {note}
      </p>
    </div>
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
    <div className={cn("rounded-xl px-3 py-2.5", highlight ? "bg-white/15 backdrop-blur" : "bg-white/5")}>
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
  prefix = "₱",
}: {
  label: string
  value: number
  onChange: (v: number) => void
  prefix?: string
}) {
  return (
    <div>
      <label className="mb-1 block text-xs font-semibold text-foreground">{label}</label>
      <div className="flex items-center rounded-lg border border-border bg-card px-3 focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/20">
        {prefix && <span className="text-sm text-muted-foreground">{prefix}</span>}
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
