"use client"

import { useState } from "react"
import {
  Users,
  ScanSearch,
  GraduationCap,
  Rocket,
  BadgeCheck,
  Zap,
  FileCheck2,
  Activity,
  Route,
  Target,
  RefreshCw,
  Eye,
  ArrowUpCircle,
  Settings2,
  Trash2,
  Check,
  Loader2,
  Globe,
  CalendarDays,
  Search,
  CheckCircle2,
} from "lucide-react"
import { cn } from "@/lib/utils"
import type { Candidate, Requisition, KpiCard } from "@/lib/types"
import { SectionCard, SectionHeader, StageBadge, ProgressBar, Avatar } from "./ui"
import { ingestRequisitions } from "@/lib/data"
import { SkillPill } from "./tier-badge"

const KPI_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  users: Users,
  "scan-search": ScanSearch,
  "graduation-cap": GraduationCap,
  rocket: Rocket,
  "badge-check": BadgeCheck,
}

const STEP_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  "file-check-2": FileCheck2,
  activity: Activity,
  route: Route,
  target: Target,
}

const KPI_ACCENTS: Record<string, { ring: string; icon: string; value: string }> = {
  indigo: { ring: "bg-indigo-50", icon: "text-indigo-600", value: "text-indigo-700" },
  sky: { ring: "bg-sky-50", icon: "text-sky-600", value: "text-sky-700" },
  amber: { ring: "bg-amber-50", icon: "text-amber-600", value: "text-amber-700" },
  emerald: { ring: "bg-emerald-50", icon: "text-emerald-600", value: "text-emerald-700" },
  violet: { ring: "bg-violet-50", icon: "text-violet-600", value: "text-violet-700" },
}

export function PipelineView({
  candidates = [],
  requisitions = [],
  onViewDetails,
  onOverride,
  onDeploy,
  onDelete,
  onRunMatchmaking,
}: {
  candidates: Candidate[]
  requisitions: Requisition[]
  onViewDetails: (c: Candidate) => void
  onOverride: (c: Candidate) => void
  onDeploy: (c: Candidate) => void
  onDelete: (c: Candidate) => void
  onRunMatchmaking: () => void
}) {
  const readyRoster = (candidates || []).filter(
    (c) => c.stage === "DEPLOYMENT_READY",
  )

  return (
    <div className="space-y-6">
      <HeroBanner candidates={candidates} onRunMatchmaking={onRunMatchmaking} />
      <KpiGrid candidates={candidates} />
      <PipelineStepper onRunMatchmaking={onRunMatchmaking} />
      <CandidateLedger
        candidates={candidates}
        onViewDetails={onViewDetails}
        onOverride={onOverride}
        onDelete={onDelete}
      />
      <div className="grid gap-6 lg:grid-cols-5">
        <DeploymentRoster roster={readyRoster} onDeploy={onDeploy} />
        <ForecastSchedule candidates={candidates} />
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <RequisitionsTable requisitions={requisitions} />
        <ScraperTool />
      </div>
    </div>
  )
}

function HeroBanner({
  candidates = [],
  onRunMatchmaking,
}: {
  candidates: Candidate[]
  onRunMatchmaking: () => void
}) {
  const readyCount = candidates.filter(
    (c) => c.stage === "DEPLOYMENT_READY",
  ).length

  return (
    <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-700 p-6 shadow-lg">
      <div className="absolute -right-8 -top-8 size-40 rounded-full bg-white/10 blur-2xl" aria-hidden />
      <div className="relative flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-white/15 backdrop-blur">
            <Zap className="size-6 text-amber-300" fill="currentColor" />
          </span>
          <div>
            <p className="font-display text-lg font-bold text-white text-balance">
              {readyCount} Talents Deployment-Ready Today
            </p>
            <p className="mt-0.5 text-sm text-blue-100">
              Average time-to-deploy slashed to <span className="font-semibold text-white">21 days</span>.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={onRunMatchmaking}
            className="flex items-center gap-2 rounded-lg bg-white px-4 py-2 text-sm font-semibold text-indigo-700 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95"
          >
            <Target className="size-4" />
            Run AI Matchmaking
          </button>
        </div>
      </div>
    </div>
  )
}

function KpiGrid({ candidates = [] }: { candidates: Candidate[] }) {
  const total = candidates.length
  const inAssessment = candidates.filter(
    (c) => c.stage === "ASSESSING" || c.stage === "TARGETING",
  ).length
  const inTraining = candidates.filter((c) => c.stage === "TRAINING").length
  const deploymentReady = candidates.filter(
    (c) => c.stage === "DEPLOYMENT_READY",
  ).length
  const redeployed = candidates.filter((c) => c.stage === "REDEPLOYED").length

  const dynamicCards: KpiCard[] = [
    { label: "Total Talent Pool", value: String(total), icon: "users", accent: "indigo" },
    { label: "In Diagnostic Assessment", value: String(inAssessment), icon: "scan-search", accent: "sky" },
    { label: "In Upskilling Training", value: String(inTraining), icon: "graduation-cap", accent: "amber" },
    { label: "Deployment Ready", value: String(deploymentReady), icon: "rocket", accent: "emerald" },
    { label: "Placed / Redeployed", value: String(redeployed), icon: "badge-check", accent: "violet" },
  ]

  return (
    <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-5">
      {dynamicCards.map((kpi) => {
        const Icon = KPI_ICONS[kpi.icon] || Users
        const accent = KPI_ACCENTS[kpi.accent] || KPI_ACCENTS.indigo
        return (
          <div
            key={kpi.label}
            className="group rounded-2xl border border-border bg-card p-4 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lg"
          >
            <span className={cn("flex size-10 items-center justify-center rounded-xl", accent.ring)}>
              <Icon className={cn("size-5", accent.icon)} />
            </span>
            <p className={cn("mt-3 font-display text-3xl font-bold tracking-tight", accent.value)}>{kpi.value}</p>
            <p className="mt-1 text-xs font-medium text-muted-foreground">{kpi.label}</p>
          </div>
        )
      })}
    </div>
  )
}

function PipelineStepper({ onRunMatchmaking }: { onRunMatchmaking: () => void }) {
  const [runningStep, setRunningStep] = useState<number | null>(null)

  const steps = [
    { id: 1, label: "Course Standardizer", icon: "file-check-2" },
    { id: 2, label: "Skill Diagnostic", icon: "activity" },
    { id: 3, label: "Pathway Generator", icon: "route" },
    { id: 4, label: "Job Matchmaker", icon: "target" },
  ]

  const handleExecute = async () => {
    setRunningStep(1)
    setTimeout(() => setRunningStep(2), 600)
    setTimeout(() => setRunningStep(3), 1200)
    setTimeout(() => setRunningStep(4), 1800)
    setTimeout(() => {
      setRunningStep(null)
      onRunMatchmaking()
    }, 2400)
  }

  return (
    <SectionCard>
      <SectionHeader
        title="4-Step AI Pipeline"
        subtitle={runningStep ? `Executing Step ${runningStep} across multi-agent engine...` : "Multi-agent workforce engine — All steps verified"}
        icon={<Activity className="size-4" />}
        action={
          <button
            onClick={handleExecute}
            disabled={runningStep !== null}
            className="flex items-center gap-2 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-all duration-200 hover:bg-muted active:scale-95 disabled:opacity-50"
          >
            {runningStep !== null ? <Loader2 className="size-3.5 animate-spin text-indigo-600" /> : <RefreshCw className="size-3.5" />}
            {runningStep !== null ? "Evaluating..." : "Re-evaluate Pipeline"}
          </button>
        }
      />
      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        {steps.map((step, i) => {
          const Icon = STEP_ICONS[step.icon] || Activity
          const isCurrentActive = runningStep === step.id
          const isDone = runningStep === null || (runningStep !== null && step.id < runningStep)

          return (
            <div key={step.id} className="flex flex-1 items-center gap-3">
              <div
                className={cn(
                  "flex flex-1 items-center gap-3 rounded-xl border p-3 transition-all duration-300",
                  isDone && "border-emerald-200 bg-emerald-50/70",
                  isCurrentActive && "border-indigo-400 bg-indigo-50 shadow-md ring-2 ring-indigo-400/20",
                )}
              >
                <span
                  className={cn(
                    "relative flex size-9 shrink-0 items-center justify-center rounded-lg transition-all duration-300",
                    isDone && "bg-emerald-500 text-white shadow-xs",
                    isCurrentActive && "bg-gradient-to-br from-blue-600 to-indigo-600 text-white shadow-md",
                  )}
                >
                  {isCurrentActive ? (
                    <Loader2 className="size-4 animate-spin" />
                  ) : isDone ? (
                    <CheckCircle2 className="size-4" />
                  ) : (
                    <Icon className="size-4" />
                  )}
                </span>
                <div className="min-w-0">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    Step {step.id}
                  </p>
                  <p className="truncate text-sm font-bold text-foreground">{step.label}</p>
                </div>
              </div>
              {i < steps.length - 1 && (
                <div className="hidden h-px w-4 shrink-0 bg-border md:block" aria-hidden />
              )}
            </div>
          )
        })}
      </div>
    </SectionCard>
  )
}

function CandidateLedger({
  candidates = [],
  onViewDetails,
  onOverride,
  onDelete,
}: {
  candidates: Candidate[]
  onViewDetails: (c: Candidate) => void
  onOverride: (c: Candidate) => void
  onDelete: (c: Candidate) => void
}) {
  const [query, setQuery] = useState("")

  const filtered = (candidates || []).filter((c) => {
    const q = query.toLowerCase()
    return (
      (c.name || "").toLowerCase().includes(q) ||
      (c.targetRole || "").toLowerCase().includes(q) ||
      (c.businessUnit || "").toLowerCase().includes(q)
    )
  })

  return (
    <SectionCard className="overflow-hidden p-0">
      <div className="flex flex-col gap-3 p-5 pb-3 sm:flex-row sm:items-center sm:justify-between">
        <SectionHeader
          title="Active Candidates Database"
          subtitle={`${filtered.length} of ${candidates.length} candidate records displayed`}
          icon={<Users className="size-4" />}
        />
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <input
            type="text"
            placeholder="Search candidate, role, or BU..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="w-full rounded-lg border border-border bg-background py-1.5 pl-9 pr-3 text-xs outline-none transition-colors focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
          />
        </div>
      </div>
      <div className="max-h-[440px] overflow-y-auto overflow-x-auto border-t border-border">
        <table className="w-full min-w-[880px] text-sm">
          <thead className="sticky top-0 z-10 bg-muted/90 backdrop-blur">
            <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-muted-foreground">
              <th className="px-5 py-3 font-semibold">Candidate</th>
              <th className="px-5 py-3 font-semibold">Target Role &amp; BU</th>
              <th className="px-5 py-3 font-semibold">Stage</th>
              <th className="px-5 py-3 font-semibold">Readiness</th>
              <th className="px-5 py-3 text-right font-semibold">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-5 py-8 text-center text-sm text-muted-foreground">
                  No candidates match your search query &quot;{query}&quot;.
                </td>
              </tr>
            ) : (
              filtered.map((c) => (
                <tr key={c.id} className="transition-colors hover:bg-muted/30">
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-3">
                      <Avatar initials={c.initials || "TC"} />
                      <span className="font-semibold text-foreground">{c.name}</span>
                    </div>
                  </td>
                  <td className="px-5 py-3">
                    <p className="font-medium text-foreground">{c.targetRole}</p>
                    <p className="text-xs text-muted-foreground">{c.businessUnit}</p>
                  </td>
                  <td className="px-5 py-3">
                    <StageBadge stage={c.stage} />
                  </td>
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-2">
                      <ProgressBar
                        value={c.readiness || 0}
                        tone={(c.readiness || 0) >= 90 ? "emerald" : (c.readiness || 0) >= 50 ? "indigo" : "amber"}
                        className="w-24"
                      />
                      <span className="w-9 text-xs font-semibold text-foreground">{c.readiness || 0}%</span>
                    </div>
                  </td>
                  <td className="px-5 py-3">
                    <div className="flex items-center justify-end gap-1.5">
                      <button
                        onClick={() => onViewDetails(c)}
                        className="flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-2.5 py-1.5 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95"
                      >
                        <Eye className="size-3.5" />
                        Details
                      </button>
                      <IconAction label="Upskill / Reassess" onClick={() => onViewDetails(c)}>
                        <ArrowUpCircle className="size-4 text-emerald-600" />
                      </IconAction>
                      <IconAction label="Override" onClick={() => onOverride(c)}>
                        <Settings2 className="size-4 text-amber-600" />
                      </IconAction>
                      <IconAction label="Delete" onClick={() => onDelete(c)}>
                        <Trash2 className="size-4 text-red-500" />
                      </IconAction>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </SectionCard>
  )
}

function IconAction({
  children,
  label,
  onClick,
}: {
  children: React.ReactNode
  label: string
  onClick: () => void
}) {
  return (
    <button
      onClick={onClick}
      title={label}
      aria-label={label}
      className="flex size-8 items-center justify-center rounded-lg border border-border bg-background transition-all duration-200 hover:bg-muted active:scale-90"
    >
      {children}
    </button>
  )
}

function DeploymentRoster({
  roster = [],
  onDeploy,
}: {
  roster: Candidate[]
  onDeploy: (c: Candidate) => void
}) {
  return (
    <SectionCard className="lg:col-span-2">
      <SectionHeader
        title="Deployment-Ready Talents"
        subtitle={`${roster.length} ready for 1-click deploy`}
        icon={<Rocket className="size-4" />}
        action={
          roster.length > 0 ? (
            <button
              onClick={() => roster.forEach((c) => onDeploy(c))}
              className="flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-emerald-600 to-teal-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95"
            >
              <Rocket className="size-3.5" />
              Quick Deploy All
            </button>
          ) : undefined
        }
      />
      <div className="space-y-3">
        {roster.length === 0 && <p className="text-sm text-muted-foreground">No talents ready right now.</p>}
        {roster.map((c) => (
          <div
            key={c.id}
            className="flex items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/60 p-3 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-sm"
          >
            <div className="flex items-center gap-3">
              <Avatar initials={c.initials || "TC"} />
              <div>
                <p className="text-sm font-semibold text-foreground">{c.name}</p>
                <p className="text-xs text-muted-foreground">
                  {c.targetRole} · {c.businessUnit}
                </p>
              </div>
            </div>
            <button
              onClick={() => onDeploy(c)}
              className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:bg-emerald-700 active:scale-95"
            >
              Deploy
            </button>
          </div>
        ))}
      </div>
    </SectionCard>
  )
}

const FORECAST_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]
const tones = [
  "bg-indigo-100 text-indigo-700",
  "bg-sky-100 text-sky-700",
  "bg-amber-100 text-amber-700",
  "bg-emerald-100 text-emerald-700",
  "bg-violet-100 text-violet-700",
]

function ForecastSchedule({ candidates = [] }: { candidates: Candidate[] }) {
  const active = (candidates || []).slice(0, 4)
  return (
    <SectionCard className="lg:col-span-3">
      <SectionHeader
        title="Day-by-Day Learning Forecast"
        subtitle="Training modules across the week"
        icon={<CalendarDays className="size-4" />}
      />
      <div className="overflow-x-auto">
        <div className="min-w-[520px]">
          <div className="mb-2 grid grid-cols-[120px_repeat(5,1fr)] gap-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            <span>Talent</span>
            {FORECAST_DAYS.map((d) => (
              <span key={d} className="text-center">
                {d}
              </span>
            ))}
          </div>
          <div className="space-y-2">
            {active.map((c, ci) => (
              <div key={c.id} className="grid grid-cols-[120px_repeat(5,1fr)] items-center gap-2">
                <span className="truncate text-xs font-semibold text-foreground">{c.name}</span>
                {FORECAST_DAYS.map((d, di) => {
                  const pathway = c.pathway || []
                  const module = pathway.length > 0 ? pathway[Math.min(di, pathway.length - 1)] : null
                  const show = (di + ci) % 2 === 0
                  return (
                    <div key={d} className="flex h-8 items-center justify-center">
                      {show && module ? (
                        <span
                          className={cn(
                            "w-full truncate rounded-md px-2 py-1 text-center text-[10px] font-semibold",
                            tones[ci % tones.length],
                          )}
                          title={module.title}
                        >
                          {module.title}
                        </span>
                      ) : (
                        <span className="h-1 w-4 rounded-full bg-slate-100" aria-hidden />
                      )}
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        </div>
      </div>
    </SectionCard>
  )
}

function RequisitionsTable({ requisitions = [] }: { requisitions: Requisition[] }) {
  return (
    <SectionCard className="lg:col-span-2">
      <SectionHeader
        title="Business Demand Requisitions"
        subtitle="Open enterprise headcount"
        icon={<Target className="size-4" />}
      />
      <div className="space-y-3">
        {(requisitions || []).map((r) => (
          <div key={r.id} className="rounded-xl border border-border p-3 transition-all duration-200 hover:bg-muted/30">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-sm font-semibold text-foreground">{r.role}</p>
                <p className="text-xs text-muted-foreground">{r.businessUnit}</p>
              </div>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-bold text-indigo-700">
                {r.headcount || 0} open
              </span>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {(r.essentialSkills || []).map((s, idx) => (
                <SkillPill
                  key={typeof s === "string" ? s : (s?.name || idx)}
                  name={typeof s === "string" ? s : (s?.name || "Skill")}
                  tier={typeof s === "string" ? "Intermediate" : (s?.tier || "Intermediate")}
                />
              ))}
            </div>
          </div>
        ))}
      </div>
    </SectionCard>
  )
}

function ScraperTool({ onIngested }: { onIngested?: () => void }) {
  const [url, setUrl] = useState("https://careers.enterprise.com/openings")
  const [bu, setBu] = useState("Globe")
  // Keywords are the ROLES to open. Free-text keywords like "Remote" are not
  // roles, so the defaults are now real PSF role names the backend recognises.
  const [tags, setTags] = useState<string[]>(["Data Scientist", "Data Engineer"])
  const [running, setRunning] = useState(false)

  const [result, setResult] = useState<string | null>(null)

  const runScraper = async () => {
    setRunning(true)
    setResult(null)
    // POST /ld/jobs/ingest takes a LIST of requisitions, not { url, keywords }.
    // Each keyword is treated as a role to open against the selected BU.
    const items = tags.map((role) => ({
      bu_name: bu,
      role: role.trim(),
      essential_skills: [] as string[],
      active_vacancies: 1,
    }))
    const res = await ingestRequisitions(items)
    setResult(res.ok ? `Ingested ${items.length} requisition(s).` : `Failed — ${res.detail}`)
    setRunning(false)
    if (res.ok) onIngested?.()
  }

  return (
    <SectionCard>
      <SectionHeader
        title="Requisition Scraper"
        subtitle="Auto-ingest open roles"
        icon={<Globe className="size-4" />}
      />
      <div className="space-y-3">
        <div>
          <label className="mb-1.5 block text-xs font-semibold text-foreground">Target URL</label>
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none transition-colors focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
          />
        </div>
        <div>
          <label className="mb-1.5 block text-xs font-semibold text-foreground">Filter Keywords</label>
          <div className="flex flex-wrap gap-1.5">
            {tags.map((t) => (
              <span
                key={t}
                className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700"
              >
                {t}
                <button
                  type="button"
                  onClick={() => setTags(tags.filter((x) => x !== t))}
                  className="text-indigo-400 hover:text-indigo-600"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        </div>
        <button
          type="button"
          onClick={runScraper}
          disabled={running}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95 disabled:opacity-70"
        >
          {running ? <Loader2 className="size-4 animate-spin" /> : <Globe className="size-4" />}
          {running ? "Scraping Jobs..." : "Run Scraper"}
        </button>
      </div>
    </SectionCard>
  )
}
