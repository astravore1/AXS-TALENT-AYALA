"use client"

import { useEffect, useState } from "react"
import { BarChart3, Layers, Gauge, Users2, TriangleAlert, LineChart } from "lucide-react"
import { cn } from "@/lib/utils"
import type { Candidate, CompetencyTier } from "@/lib/types"
import { fetchAnalytics, fetchMetrics, type AnalyticsData, type MetricsData } from "@/lib/data"
import { SectionCard, SectionHeader } from "./ui"

const peso = (n: number) => `₱${(n ?? 0).toLocaleString("en-PH", { maximumFractionDigits: 0 })}`

/**
 * ROUND 1.3 — this view previously contained ZERO fetch calls. It rendered the
 * SKILL_GAP_MATRIX / BU_READINESS / SPRINT_THROUGHPUT constants from lib/data.ts,
 * so the numbers never moved no matter what happened to the roster.
 *
 * Everything below is now derived from live data:
 *   - Skill Gap Matrix   -> per-candidate `categories` (0-4 per domain)
 *   - BU Readiness       -> mean readiness grouped by target BU
 *   - Pipeline Funnel    -> GET /ld/metrics
 *   - Ledger strip       -> GET /ld/analytics (ledger_summary)
 *   - Drift / projections-> GET /ld/analytics
 *
 * The old "Upskilling Sprint Throughput" chart (a fixed Jan-Jun trend) has been
 * replaced by the pipeline funnel: there is no backend time series behind it,
 * so any trend line would have been decorative.
 */
export function AnalyticsView({ candidates }: { candidates: Candidate[] }) {
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null)
  const [metrics, setMetrics] = useState<MetricsData | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    Promise.all([fetchAnalytics(), fetchMetrics()]).then(([a, m]) => {
      if (cancelled) return
      setAnalytics(a)
      setMetrics(m)
      setLoading(false)
    })
    return () => {
      cancelled = true
    }
  }, [])

  const summary = analytics?.ledger_summary

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-border bg-card p-5 shadow-sm">
        <div className="flex items-center gap-3">
          <span className="flex size-10 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 to-indigo-600 text-white">
            <BarChart3 className="size-5" />
          </span>
          <div>
            <h2 className="font-display text-lg font-semibold text-foreground">Deep Talent Analytics</h2>
            <p className="text-sm text-muted-foreground">
              Executive workforce distribution &amp; aggregate readiness intelligence
              {loading && " — loading…"}
            </p>
          </div>
        </div>
      </div>

      {analytics && summary && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Kpi label="Gross Savings" value={peso(analytics.total_savings_php)} tone="emerald" />
          <Kpi label="Net Savings" value={peso(summary.net_savings_php)} tone="indigo" />
          <Kpi label="Net ROI" value={`${analytics.roi_percentage}%`} tone="indigo" />
          <Kpi
            label="Modules Completed"
            value={String(summary.modules_completed)}
            sub={`${summary.evidenced_competencies} evidenced · ${summary.asserted_competencies} asserted`}
            tone="amber"
          />
        </div>
      )}

      <SkillGapMatrix candidates={candidates} />

      <div className="grid gap-6 lg:grid-cols-2">
        <BuReadiness candidates={candidates} />
        <PipelineFunnel metrics={metrics} />
      </div>

      {analytics && analytics.projected_requirements?.length > 0 && (
        <ProjectedDemand rows={analytics.projected_requirements} />
      )}

      {analytics && analytics.compliance_drift_logs?.length > 0 && (
        <DriftLog rows={analytics.compliance_drift_logs} />
      )}
    </div>
  )
}

function Kpi({
  label,
  value,
  sub,
  tone,
}: {
  label: string
  value: string
  sub?: string
  tone: "emerald" | "indigo" | "amber"
}) {
  const tones: Record<string, string> = {
    emerald: "text-emerald-600",
    indigo: "text-indigo-600",
    amber: "text-amber-600",
  }
  return (
    <div className="rounded-2xl border border-border bg-card p-4 shadow-sm">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className={cn("mt-1 font-display text-2xl font-bold", tones[tone])}>{value}</p>
      {sub && <p className="mt-0.5 text-[11px] text-muted-foreground">{sub}</p>}
    </div>
  )
}

const TIER_COLORS: Record<string, string> = {
  Beginner: "bg-amber-400",
  Intermediate: "bg-sky-500",
  Expert: "bg-emerald-500",
}

const DOMAINS = ["Technical", "Data", "Business", "Soft Skills"] as const

function bandOf(score: number): CompetencyTier {
  if (score <= 0) return "No Evidence"
  if (score < 1.6) return "Beginner"
  if (score < 3.0) return "Intermediate"
  return "Expert"
}

/** Counts candidates per proficiency band, per domain, from real scores. */
function SkillGapMatrix({ candidates }: { candidates: Candidate[] }) {
  const rows = DOMAINS.map((domain) => {
    const counts = { Beginner: 0, Intermediate: 0, Expert: 0 }
    candidates.forEach((c) => {
      const score = c.domainScores?.[domain] ?? 0
      const band = bandOf(score)
      if (band in counts) counts[band as keyof typeof counts] += 1
    })
    return { domain, ...counts }
  })
  const max = Math.max(1, ...rows.flatMap((r) => [r.Beginner, r.Intermediate, r.Expert]))

  return (
    <SectionCard>
      <SectionHeader
        title="Skill Gap Matrix"
        subtitle={`Workforce proficiency across key domains — ${candidates.length} candidates`}
        icon={<Layers className="size-4" />}
        action={
          <div className="flex items-center gap-3 text-xs font-medium text-muted-foreground">
            {(["Beginner", "Intermediate", "Expert"] as const).map((t) => (
              <span key={t} className="flex items-center gap-1.5">
                <span className={cn("size-2.5 rounded-full", TIER_COLORS[t])} />
                {t}
              </span>
            ))}
          </div>
        }
      />
      {candidates.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">No candidates loaded.</p>
      ) : (
        <div className="space-y-5">
          {rows.map((row) => (
            <div key={row.domain}>
              <p className="mb-2 text-sm font-semibold text-foreground">{row.domain}</p>
              <div className="flex items-end gap-2">
                {(["Beginner", "Intermediate", "Expert"] as const).map((tier) => {
                  const value = row[tier]
                  return (
                    <div key={tier} className="flex flex-1 flex-col items-center gap-1.5">
                      <span className="text-xs font-bold text-foreground">{value}</span>
                      <div className="flex h-32 w-full items-end rounded-lg bg-slate-100">
                        <div
                          className={cn("w-full rounded-lg transition-all duration-700", TIER_COLORS[tier])}
                          style={{ height: `${(value / max) * 100}%` }}
                        />
                      </div>
                      <span className="text-[11px] font-medium text-muted-foreground">{tier}</span>
                    </div>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </SectionCard>
  )
}

/** Mean readiness grouped by target business unit. */
function BuReadiness({ candidates }: { candidates: Candidate[] }) {
  const byBu = new Map<string, number[]>()
  candidates.forEach((c) => {
    const bu = c.businessUnit || "Unassigned"
    byBu.set(bu, [...(byBu.get(bu) || []), c.readiness])
  })
  const rows = Array.from(byBu.entries())
    .map(([unit, vals]) => ({
      unit,
      readiness: Math.round(vals.reduce((a, b) => a + b, 0) / vals.length),
      count: vals.length,
    }))
    .sort((a, b) => b.readiness - a.readiness)

  return (
    <SectionCard>
      <SectionHeader
        title="Business Unit Readiness"
        subtitle="Mean deployment readiness by target BU"
        icon={<Gauge className="size-4" />}
      />
      {rows.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">No candidates loaded.</p>
      ) : (
        <div className="space-y-4">
          {rows.map((bu) => (
            <div key={bu.unit}>
              <div className="mb-1.5 flex items-center justify-between text-sm">
                <span className="font-medium text-foreground">
                  {bu.unit}{" "}
                  <span className="text-xs text-muted-foreground">
                    ({bu.count} candidate{bu.count === 1 ? "" : "s"})
                  </span>
                </span>
                <span className="font-bold text-foreground">{bu.readiness}%</span>
              </div>
              <div className="h-3 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className={cn(
                    "h-full rounded-full bg-gradient-to-r transition-all duration-700",
                    bu.readiness >= 80
                      ? "from-emerald-400 to-emerald-600"
                      : bu.readiness >= 60
                        ? "from-sky-400 to-indigo-600"
                        : "from-amber-400 to-amber-500",
                  )}
                  style={{ width: `${Math.min(100, bu.readiness)}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </SectionCard>
  )
}

const FUNNEL_TONES: Record<string, string> = {
  Assessing: "from-sky-400 to-sky-600",
  Targeting: "from-indigo-400 to-indigo-600",
  Training: "from-amber-400 to-amber-500",
  "Deployment Ready": "from-emerald-400 to-emerald-600",
  Redeployed: "from-violet-400 to-violet-600",
}

function PipelineFunnel({ metrics }: { metrics: MetricsData | null }) {
  const funnel = metrics?.funnel || {}
  const entries = Object.entries(funnel)
  const max = Math.max(1, ...entries.map(([, v]) => v))

  return (
    <SectionCard>
      <SectionHeader
        title="Pipeline Funnel"
        subtitle={metrics ? `Avg sprint ${metrics.avg_sprint_days} days` : "Live candidate distribution"}
        icon={<Users2 className="size-4" />}
      />
      {entries.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">Metrics unavailable.</p>
      ) : (
        <div className="flex h-48 items-end justify-between gap-3">
          {entries.map(([stage, count]) => (
            <div key={stage} className="flex flex-1 flex-col items-center gap-2">
              <span className="text-xs font-bold text-foreground">{count}</span>
              <div className="flex w-full flex-1 items-end">
                <div
                  className={cn(
                    "w-full rounded-t-lg bg-gradient-to-t transition-all duration-700",
                    FUNNEL_TONES[stage] || "from-slate-300 to-slate-400",
                  )}
                  style={{ height: `${Math.max(4, (count / max) * 100)}%` }}
                />
              </div>
              <span className="text-center text-[10px] font-medium leading-tight text-muted-foreground">{stage}</span>
            </div>
          ))}
        </div>
      )}
    </SectionCard>
  )
}

function ProjectedDemand({
  rows,
}: {
  rows: { bu: string; role: string; current: number; projected_q3: number; projected_q4: number }[]
}) {
  return (
    <SectionCard>
      <SectionHeader
        title="Projected Requirements"
        subtitle="Forecast headcount demand by business unit"
        icon={<LineChart className="size-4" />}
      />
      <div className="overflow-hidden rounded-xl border border-border">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-muted/60 text-left text-[11px] uppercase tracking-wide text-muted-foreground">
              <th className="px-3 py-2 font-semibold">Business Unit</th>
              <th className="px-3 py-2 font-semibold">Role</th>
              <th className="px-3 py-2 text-center font-semibold">Now</th>
              <th className="px-3 py-2 text-center font-semibold">Q3</th>
              <th className="px-3 py-2 text-center font-semibold">Q4</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((r) => (
              <tr key={`${r.bu}-${r.role}`} className="transition-colors hover:bg-muted/30">
                <td className="px-3 py-2.5 font-medium text-foreground">{r.bu}</td>
                <td className="px-3 py-2.5 text-xs text-muted-foreground">{r.role}</td>
                <td className="px-3 py-2.5 text-center">{r.current}</td>
                <td className="px-3 py-2.5 text-center text-indigo-600">{r.projected_q3}</td>
                <td className="px-3 py-2.5 text-center font-semibold text-indigo-700">{r.projected_q4}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </SectionCard>
  )
}

const ALERT_TONES: Record<string, string> = {
  CRITICAL: "border-red-200 bg-red-50/60 text-red-700",
  WARNING: "border-amber-200 bg-amber-50/60 text-amber-700",
  INFO: "border-sky-200 bg-sky-50/60 text-sky-700",
}

function DriftLog({ rows }: { rows: { timestamp: string; bu: string; alert_level: string; message: string }[] }) {
  return (
    <SectionCard>
      <SectionHeader
        title="Compliance Drift Log"
        subtitle="Business-unit requirement changes affecting candidate passports"
        icon={<TriangleAlert className="size-4" />}
      />
      <div className="space-y-2">
        {rows.map((r, i) => (
          <div
            key={`${r.timestamp}-${i}`}
            className={cn("rounded-xl border p-3", ALERT_TONES[r.alert_level] || ALERT_TONES.INFO)}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wide">
                {r.alert_level} · {r.bu}
              </span>
              <span className="text-[11px] text-muted-foreground">{r.timestamp}</span>
            </div>
            <p className="mt-1 text-xs text-foreground">{r.message}</p>
          </div>
        ))}
      </div>
    </SectionCard>
  )
}
