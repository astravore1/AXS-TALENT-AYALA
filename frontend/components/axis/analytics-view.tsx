"use client"

import { BarChart3, Layers, Gauge, TrendingDown } from "lucide-react"
import { cn } from "@/lib/utils"
import { SKILL_GAP_MATRIX, BU_READINESS, SPRINT_THROUGHPUT } from "@/lib/data"
import { SectionCard, SectionHeader } from "./ui"

export function AnalyticsView() {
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
            </p>
          </div>
        </div>
      </div>

      <SkillGapMatrix />

      <div className="grid gap-6 lg:grid-cols-2">
        <BuReadiness />
        <SprintThroughput />
      </div>
    </div>
  )
}

const TIER_COLORS = {
  Beginner: "bg-amber-400",
  Intermediate: "bg-sky-500",
  Expert: "bg-emerald-500",
}

function SkillGapMatrix() {
  const max = Math.max(
    ...SKILL_GAP_MATRIX.flatMap((d) => [d.Beginner, d.Intermediate, d.Expert]),
  )
  return (
    <SectionCard>
      <SectionHeader
        title="Skill Gap Matrix"
        subtitle="Workforce proficiency across key domains"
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
      <div className="space-y-5">
        {SKILL_GAP_MATRIX.map((row) => (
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
    </SectionCard>
  )
}

function BuReadiness() {
  return (
    <SectionCard>
      <SectionHeader
        title="Business Unit Readiness"
        subtitle="Deployment readiness by department"
        icon={<Gauge className="size-4" />}
      />
      <div className="space-y-4">
        {BU_READINESS.map((bu) => (
          <div key={bu.unit}>
            <div className="mb-1.5 flex items-center justify-between text-sm">
              <span className="font-medium text-foreground">{bu.unit}</span>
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
                style={{ width: `${bu.readiness}%` }}
              />
            </div>
          </div>
        ))}
      </div>
    </SectionCard>
  )
}

function SprintThroughput() {
  const max = Math.max(...SPRINT_THROUGHPUT.map((s) => s.days))
  const min = Math.min(...SPRINT_THROUGHPUT.map((s) => s.days))
  return (
    <SectionCard>
      <SectionHeader
        title="Upskilling Sprint Throughput"
        subtitle="Average time-to-upskill trend (days)"
        icon={<TrendingDown className="size-4" />}
        action={
          <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
            −38% since Jan
          </span>
        }
      />
      <div className="flex h-48 items-end justify-between gap-3">
        {SPRINT_THROUGHPUT.map((s) => {
          const heightPct = 30 + ((s.days - min) / (max - min || 1)) * 70
          return (
            <div key={s.month} className="flex flex-1 flex-col items-center gap-2">
              <span className="text-xs font-bold text-foreground">{s.days}d</span>
              <div className="flex w-full flex-1 items-end">
                <div
                  className="w-full rounded-t-lg bg-gradient-to-t from-blue-600 to-indigo-400 transition-all duration-700"
                  style={{ height: `${heightPct}%` }}
                />
              </div>
              <span className="text-[11px] font-medium text-muted-foreground">{s.month}</span>
            </div>
          )
        })}
      </div>
    </SectionCard>
  )
}
