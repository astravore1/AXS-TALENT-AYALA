"use client"

import { useEffect, useState, Fragment } from "react"
import {
  ClipboardList,
  Route,
  Target,
  LineChart,
  Check,
  X,
  CircleCheck,
  CircleAlert,
  ArrowRight,
  RefreshCw,
  Settings2,
  ChevronDown,
} from "lucide-react"
import { cn } from "@/lib/utils"
import type { Candidate, Competency } from "@/lib/types"
import { Modal } from "./modal"
import { TierBadge } from "./tier-badge"
import { fetchCompanyMatches, fetchPsfRoles, scoreToTier, type CompanyMatches, type PsfRole } from "@/lib/data"

type TabKey = "audit" | "pathway" | "fit" | "simulator"

const TABS: { key: TabKey; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "audit", label: "Competency Audit", icon: ClipboardList },
  { key: "pathway", label: "Upskilling Pathway", icon: Route },
  { key: "fit", label: "AI Fit & Placement", icon: Target },
  { key: "simulator", label: "Career Simulator", icon: LineChart },
]

export function TalentDetailsDrawer({
  candidate,
  open,
  onClose,
  onUpskill,
  onBypass,
  onMarkWeek,
}: {
  candidate: Candidate | null
  open: boolean
  onClose: () => void
  onUpskill: (c: Candidate) => void
  onBypass: (c: Candidate) => void
  onMarkWeek: (candidateId: string, week: number, newStatus?: "DONE" | "READY") => void
}) {
  const [tab, setTab] = useState<TabKey>("audit")
  const [displayTab, setDisplayTab] = useState<TabKey>("audit")
  const [transitioning, setTransitioning] = useState(false)

  const handleTabChange = (next: TabKey) => {
    if (next === tab || transitioning) return
    setTab(next)
    setTransitioning(true)
    setTimeout(() => {
      setDisplayTab(next)
      setTransitioning(false)
    }, 150)
  }

  if (!candidate) return null

  return (
    <Modal
      open={open}
      onClose={onClose}
      variant="center"
      size="xl"
      showHeader={false}
      footer={
        <>
          <button
            onClick={() => onUpskill(candidate)}
            className="flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95"
          >
            <RefreshCw className="size-3.5" />
            Upskill / Reassess
          </button>
          <button
            onClick={() => onBypass(candidate)}
            className="flex items-center gap-1.5 rounded-lg border border-border bg-background px-3.5 py-2 text-xs font-semibold text-foreground transition-all duration-200 hover:bg-muted active:scale-95"
          >
            <Settings2 className="size-3.5 text-amber-600" />
            Bypass / Edit Path
          </button>
          <button
            onClick={onClose}
            className="rounded-lg px-3.5 py-2 text-xs font-semibold text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            Close Details
          </button>
        </>
      }
    >
      <HeaderBanner candidate={candidate} onClose={onClose} />

      {/* Tabs */}
      <div className="mt-4 flex gap-1 rounded-xl bg-muted/80 p-1 [&::-webkit-scrollbar]:hidden [-ms-overflow-style:none] [scrollbar-width:none]">
        {TABS.map((t) => {
          const Icon = t.icon
          const active = tab === t.key
          return (
            <button
              key={t.key}
              onClick={() => handleTabChange(t.key)}
              className={cn(
                "flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-2 text-xs font-semibold transition-all duration-200",
                active ? "bg-card text-indigo-700 shadow-sm" : "text-muted-foreground hover:text-foreground",
              )}
            >
              <Icon className="size-4" />
              <span className="hidden sm:inline">{t.label}</span>
            </button>
          )
        })}
      </div>

      {/* Tab Panel Frame Container - Clips scrolling content cleanly within card bounds */}
      <div className="mt-3.5 overflow-hidden rounded-2xl border border-border/80 bg-slate-50/50 p-3 shadow-2xs">
        <div className="h-[460px] overflow-y-auto pr-1 [scrollbar-gutter:stable]">
          <div className={cn("transition-all duration-150 ease-out", transitioning ? "opacity-0 scale-[0.99]" : "opacity-100 scale-100")}>
            {displayTab === "audit" && <CompetencyAudit candidate={candidate} />}
            {displayTab === "pathway" && <PathwayTab candidate={candidate} onMarkWeek={onMarkWeek} />}
            {displayTab === "fit" && <FitTab candidate={candidate} />}
            {displayTab === "simulator" && <SimulatorTab candidate={candidate} />}
          </div>
        </div>
      </div>
    </Modal>
  )
}

function ReadinessDial({ value }: { value: number }) {
  const r = 26
  const c = 2 * Math.PI * r
  const offset = c - (value / 100) * c
  const tone = value >= 90 ? "#10b981" : value >= 50 ? "#4f46e5" : "#f59e0b"
  return (
    <div className="relative flex size-16 items-center justify-center">
      <svg className="size-16 -rotate-90" viewBox="0 0 64 64">
        <circle cx="32" cy="32" r={r} fill="none" stroke="#e2e8f0" strokeWidth="6" />
        <circle
          cx="32"
          cy="32"
          r={r}
          fill="none"
          stroke={tone}
          strokeWidth="6"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={offset}
          className="transition-all duration-700"
        />
      </svg>
      <span className="absolute text-sm font-bold text-foreground">{value}%</span>
    </div>
  )
}

function HeaderBanner({ candidate, onClose }: { candidate: Candidate; onClose: () => void }) {
  return (
    <div className="flex items-center justify-between rounded-2xl border border-border bg-card p-4 shadow-2xs">
      <div className="flex items-center gap-3.5">
        <span className="flex size-12 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 font-display text-base font-bold text-white shadow-md">
          {candidate.initials}
        </span>
        <div>
          <p className="font-display text-base font-bold text-foreground">{candidate.name}</p>
          <p className="text-sm text-muted-foreground">{candidate.targetRole} · {candidate.businessUnit}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
              {candidate.openings} Openings
            </span>
            <span
              className={cn(
                "rounded-full px-2 py-0.5 text-[11px] font-semibold",
                candidate.evaluationStatus === "Current"
                  ? "bg-emerald-100 text-emerald-700"
                  : "bg-amber-100 text-amber-700",
              )}
            >
              {candidate.evaluationStatus}
            </span>
          </div>
        </div>
      </div>
      <div className="flex items-center gap-4">
        <div className="flex flex-col items-center">
          <ReadinessDial value={candidate.readiness} />
          <span className="mt-1 text-[11px] font-medium text-muted-foreground">Readiness</span>
        </div>
        <button
          onClick={onClose}
          className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground active:scale-95 ml-2"
          aria-label="Close details"
        >
          <X className="size-4" />
        </button>
      </div>
    </div>
  )
}

const DOMAIN_BADGE_STYLES: Record<Competency["domain"], string> = {
  Technical: "bg-indigo-50 text-indigo-700 border-indigo-200/80",
  Data: "bg-teal-50 text-teal-700 border-teal-200/80",
  Business: "bg-purple-50 text-purple-700 border-purple-200/80",
  "Soft Skills": "bg-amber-50 text-amber-700 border-amber-200/80",
}

function CompetencyAudit({ candidate }: { candidate: Candidate }) {
  const domains: Competency["domain"][] = ["Technical", "Data", "Business", "Soft Skills"]

  // Group competencies by domain
  const domainGroup: Record<Competency["domain"], Competency[]> = {
    Technical: [],
    Data: [],
    Business: [],
    "Soft Skills": [],
  }

  candidate.competencies.forEach((comp) => {
    const d = comp.domain && comp.domain in domainGroup ? comp.domain : "Technical"
    domainGroup[d].push(comp)
  })

  // Calculate domain score averages accurately
  const domainScores: Record<Competency["domain"], number> = {
    Technical: 0,
    Data: 0,
    Business: 0,
    "Soft Skills": 0,
  }

  domains.forEach((d) => {
    const comps = domainGroup[d]
    if (comps.length > 0) {
      const sum = comps.reduce((acc, c) => acc + (c.score ?? 2.0), 0)
      domainScores[d] = Math.round((sum / comps.length) * 10) / 10
    } else {
      domainScores[d] = candidate.domainScores?.[d] || 0.0
    }
  })

  // Default all categories open for instant visibility
  const [openDomains, setOpenDomains] = useState<Record<string, boolean>>({
    Technical: true,
    Data: true,
    Business: true,
    "Soft Skills": true,
  })

  const toggleDomain = (domain: string) => {
    setOpenDomains((prev) => ({ ...prev, [domain]: !prev[domain] }))
  }

  const dotColors: Record<Competency["domain"], string> = {
    Technical: "bg-indigo-500",
    Data: "bg-teal-500",
    Business: "bg-purple-500",
    "Soft Skills": "bg-amber-500",
  }

  return (
    <div className="space-y-4">
      {/* Top Overall Skill Domain Summary Cards (Clickable Toggles) */}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {domains.map((domain) => {
          const score = domainScores[domain]
          const tier = scoreToTier(score)
          const count = domainGroup[domain].length
          const isOpen = Boolean(openDomains[domain])
          return (
            <button
              key={domain}
              onClick={() => toggleDomain(domain)}
              className={cn(
                "rounded-xl border p-3 text-left transition-all duration-200 hover:shadow-xs active:scale-[0.99]",
                isOpen ? "border-indigo-300 bg-indigo-50/20 shadow-2xs ring-1 ring-indigo-200" : "border-border bg-card",
              )}
            >
              <div className="flex items-center justify-between">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{domain}</p>
                <span className="text-[10px] font-medium text-slate-400">{count} {count === 1 ? "skill" : "skills"}</span>
              </div>
              <div className="mt-2 flex items-center justify-between">
                <TierBadge tier={tier} score={score > 0 ? score : undefined} showDot />
                <ChevronDown className={cn("size-3.5 text-muted-foreground transition-transform duration-200", isOpen && "rotate-180")} />
              </div>
            </button>
          )
        })}
      </div>
      {/* SINGLE UNIFIED FIXED-COLUMN AUDIT TABLE */}
      <div className="overflow-hidden rounded-xl border border-border bg-card shadow-2xs">
        <table className="w-full table-fixed text-sm">
          <thead>
            <tr className="border-b border-border bg-muted/60 text-left text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              <th className="w-[45%] px-4 py-2.5">Competency Skill</th>
              <th className="w-[15%] px-4 py-2.5">Target</th>
              <th className="w-[22%] px-4 py-2.5">Proficiency &amp; Grade</th>
              <th className="w-[18%] px-4 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border/50">
            {domains.map((domain) => {
              const comps = domainGroup[domain]
              if (comps.length === 0) return null
              const isOpen = Boolean(openDomains[domain])

              return (
                <Fragment key={domain}>
                  {/* Category Drop Box Toggle Row */}
                  <tr
                    onClick={() => toggleDomain(domain)}
                    className="cursor-pointer border-b border-border/80 bg-muted/40 transition-colors hover:bg-muted/70"
                  >
                    <td colSpan={4} className="px-4 py-2.5">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2.5">
                          <span className={cn("rounded-md border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider", DOMAIN_BADGE_STYLES[domain])}>
                            {domain}
                          </span>
                          <span className="text-xs font-semibold text-foreground">
                            {domain} Category Audit
                          </span>
                          <span className="rounded-full bg-slate-200/80 px-2 py-0.5 text-[10px] font-semibold text-slate-700">
                            {comps.length} {comps.length === 1 ? "skill" : "skills"}
                          </span>
                        </div>

                        <div className="flex items-center gap-2.5 text-muted-foreground">
                          <span className="text-[11px] font-medium">
                            Avg Grade: <strong className="font-semibold text-foreground">{domainScores[domain].toFixed(1)}</strong>
                          </span>
                          <ChevronDown className={cn("size-4 text-muted-foreground transition-transform duration-300", isOpen && "rotate-180")} />
                        </div>
                      </div>
                    </td>
                  </tr>

                  {/* Competency Skill Rows with Smooth CSS Grid Height & Fade Expansion */}
                  <tr className="border-none">
                    <td colSpan={4} className="p-0 border-none">
                      <div
                        className={cn(
                          "grid transition-all duration-300 ease-in-out",
                          isOpen ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0 pointer-events-none",
                        )}
                      >
                        <div className="overflow-hidden">
                          <table className="w-full table-fixed text-sm">
                            <tbody className="divide-y divide-border/40">
                              {comps.map((comp, idx) => (
                                <tr key={`${domain}-${idx}`} className="transition-colors hover:bg-muted/20">
                                  <td className="w-[45%] px-4 py-2.5">
                                    <div className="flex items-center gap-2.5">
                                      <span className={cn("size-2 shrink-0 rounded-full", dotColors[domain])} />
                                      <span className="font-medium text-foreground">{comp.name}</span>
                                    </div>
                                  </td>
                                  <td className="w-[15%] px-4 py-2.5 text-xs text-muted-foreground">{comp.targetLevel}</td>
                                  <td className="w-[22%] px-4 py-2.5">
                                    <TierBadge tier={comp.proficiency} score={comp.score} />
                                  </td>
                                  <td className="w-[18%] px-4 py-2.5">
                                    {comp.met ? (
                                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-600 whitespace-nowrap">
                                        <CircleCheck className="size-3.5 shrink-0" />
                                        Met
                                      </span>
                                    ) : (
                                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-red-500 whitespace-nowrap">
                                        <CircleAlert className="size-3.5 shrink-0" />
                                        Needs development
                                      </span>
                                    )}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    </td>
                  </tr>
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const WEEK_STATUS_STYLE: Record<string, string> = {
  DONE: "bg-emerald-100 text-emerald-700",
  ACTIVE: "bg-indigo-100 text-indigo-700",
  READY: "bg-sky-100 text-sky-700",
  LOCKED: "bg-slate-100 text-slate-500",
}

function PathwayTab({
  candidate,
  onMarkWeek,
}: {
  candidate: Candidate
  onMarkWeek: (candidateId: string, week: number, newStatus?: "DONE" | "READY") => void
}) {
  return (
    <div className="space-y-4">
      {/* Workflow Explanation Banner */}
      <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/50 p-3.5 shadow-2xs">
        <div className="flex items-start gap-2.5">
          <Route className="mt-0.5 size-4 shrink-0 text-indigo-600" />
          <div className="text-xs text-indigo-950">
            <span className="font-semibold text-indigo-900">4-Week Upskilling Pathway Workflow:</span>
            <p className="mt-0.5 text-indigo-800/90 leading-relaxed">
              Clicking <strong className="font-semibold text-indigo-950">&quot;Upskill / Reassess&quot;</strong> triggers the AI Diagnostic &amp; Routing Agent to simulate training execution for the next active week. Marking a week <strong className="font-semibold text-indigo-950">&quot;Not Yet&quot;</strong> resets that module for re-evaluation.
            </p>
          </div>
        </div>
      </div>

      {/* Week Cards Grid */}
      <div className="grid gap-3.5 sm:grid-cols-2">
        {candidate.pathway.map((week) => {
          const isDone = week.status === "DONE"
          return (
            <div
              key={week.week}
              className={cn(
                "flex flex-col justify-between rounded-xl border p-4 transition-all duration-200 shadow-2xs",
                isDone ? "border-emerald-200 bg-emerald-50/15" : "border-border bg-card hover:shadow-xs",
              )}
            >
              <div>
                <div className="flex items-center justify-between gap-2 border-b border-border/60 pb-2.5">
                  <div>
                    <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Week {week.week}</p>
                    <h4 className="font-display text-xs font-bold text-foreground text-balance mt-0.5">{week.title}</h4>
                  </div>
                  <span
                    className={cn(
                      "rounded-full px-2 py-0.5 text-[10px] font-bold uppercase shrink-0",
                      WEEK_STATUS_STYLE[week.status] || WEEK_STATUS_STYLE.READY,
                    )}
                  >
                    {week.status}
                  </span>
                </div>

                {/* Specific Module Accomplishment Checklist */}
                <div className="mt-3 space-y-2">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">Required Skill Modules:</p>
                  <ul className="space-y-1.5">
                    {week.skills.map((s, idx) => (
                      <li
                        key={idx}
                        className="flex items-center justify-between rounded-lg border border-border/50 bg-muted/30 px-2.5 py-1.5 text-xs"
                      >
                        <div className="flex items-center gap-2">
                          <span className={cn("size-2 rounded-full", isDone ? "bg-emerald-500" : "bg-indigo-500")} />
                          <span className="font-medium text-foreground">{s.name}</span>
                        </div>
                        <span className="rounded-md bg-card px-1.5 py-0.5 text-[10px] font-semibold text-slate-600 border border-border/80">
                          {s.tier || "Target: Expert"}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>

              {/* Action Buttons */}
              <div className="mt-4 flex gap-2 pt-2 border-t border-border/40">
                <button
                  onClick={() => onMarkWeek(candidate.id, week.week, "DONE")}
                  disabled={isDone || week.status === "LOCKED"}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-semibold text-white transition-all duration-200 hover:bg-emerald-700 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Check className="size-3.5" />
                  Mark Accomplished
                </button>
                <button
                  onClick={() => onMarkWeek(candidate.id, week.week, "READY")}
                  disabled={week.status === "LOCKED" || week.status === "READY" || week.status === "ACTIVE"}
                  className="flex items-center justify-center gap-1 rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition-all duration-200 hover:bg-slate-100 hover:text-slate-900 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <X className="size-3.5 text-slate-500" />
                  Not Yet
                </button>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function FitTab({ candidate }: { candidate: Candidate }) {
  const metComps = candidate.competencies.filter((c) => c.met || c.score >= 2.5)
  const strengths =
    candidate.verifiedStrengths.length > 0
      ? candidate.verifiedStrengths
      : metComps.length > 0
        ? metComps.map((c) => `${c.name} — Verified ${c.proficiency}`)
        : [
            `${candidate.targetRole} Benchmark Alignment Verified`,
            `Corporate Track Qualifications Cleared @ ${candidate.businessUnit}`,
          ]

  const unMetComps = candidate.competencies.filter((c) => !c.met)
  const bridging =
    candidate.bridgingStrategy.length > 0
      ? candidate.bridgingStrategy
      : unMetComps.length > 0
        ? [
            `Remediating ${unMetComps.length} open competency gap${unMetComps.length > 1 ? "s" : ""} via 4-week micro-learning pathway.`,
            `Priority focus: ${unMetComps.slice(0, 3).map((c) => c.name).join(", ")}.`,
            `Target placement: ${candidate.targetRole} @ ${candidate.businessUnit}.`,
          ]
        : [
            `All benchmark competencies cleared for ${candidate.targetRole}.`,
            `Candidate achieved 100% benchmark clearance for direct placement at ${candidate.businessUnit}.`,
          ]

  return (
    <div className="space-y-5">
      {/* Verified strengths */}
      <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 shadow-2xs">
        <p className="font-display text-xs font-semibold uppercase tracking-wide text-emerald-800">
          Verified Strengths &amp; Benchmark Clearance
        </p>
        <ul className="mt-2.5 space-y-2 text-xs font-medium text-emerald-950">
          {strengths.map((s, idx) => (
            <li key={idx} className="flex items-start gap-2">
              <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-600" />
              <span>{s}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* Bridging strategy */}
      <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 shadow-2xs">
        <p className="font-display text-xs font-semibold uppercase tracking-wide text-indigo-800">
          AI Bridging Strategy &amp; Recommendation
        </p>
        <ul className="mt-2.5 space-y-2 text-xs text-indigo-950">
          {bridging.map((s, i) => (
            <li key={i} className="flex items-start gap-2">
              <ArrowRight className="mt-0.5 size-4 shrink-0 text-indigo-600" />
              <span className="leading-relaxed">{s}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* Alternative roles */}
      {candidate.alternativeRoles.length > 0 && (
        <div className="rounded-xl border border-border bg-card p-4 shadow-2xs">
          <p className="font-display text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Alternative Career Fit Options
          </p>
          <div className="mt-2 divide-y divide-border">
            {candidate.alternativeRoles.map((alt) => (
              <div key={alt.role} className="flex items-center justify-between py-2 text-xs">
                <div>
                  <p className="font-semibold text-foreground">{alt.role}</p>
                  <p className="text-muted-foreground">{alt.whyNotYet}</p>
                </div>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 font-bold text-foreground">
                  {alt.fit}%
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

/**
 * ROUND 1.4 — the Career Simulator was entirely static.
 *
 * `candidate.careerPath` fell back to a single hardcoded stage because the
 * backend never returns `career_path`, and `alternativeRoles` was always []
 * so that panel never rendered at all. Savings was the ₱150,000 placeholder.
 *
 * Both data sources existed already:
 *   GET /ld/talents/{id}/company_matches -> ranked alternative roles with
 *       fit %, verdict, and the specific competencies short
 *   GET /psf/roles -> all 31 roles with career_path, so the progression
 *       ladder is built from roles sharing the candidate's own career path,
 *       ordered by required-competency count.
 */
function SimulatorTab({ candidate }: { candidate: Candidate }) {
  const [matches, setMatches] = useState<CompanyMatches | null>(null)
  const [roles, setRoles] = useState<PsfRole[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    Promise.all([fetchCompanyMatches(candidate.id, 5), fetchPsfRoles()]).then(([m, r]) => {
      if (cancelled) return
      setMatches(m)
      setRoles(r)
      setLoading(false)
    })
    return () => {
      cancelled = true
    }
  }, [candidate.id])

  const declared = matches?.declared_fit
  /* declared_fit is null whenever the candidate's declared role is not listed
   * for their business unit in psf_matchmaker.COMPANY_ROLE_MAP — e.g. a Data
   * Analyst assigned to Globe, since Globe's list has no Data Analyst. It is
   * NOT about PSF membership. Fall back to resolving the target role against
   * /psf/roles so the progression ladder still renders. */
  const roleEntry = roles.find(
    (r) => r.role.toLowerCase() === (candidate.targetRole || "").toLowerCase(),
  )
  const careerPath = declared?.career_path || roleEntry?.career_path

  // The ladder: every PSF role on the same career path, ordered by how many
  // competencies it demands. That ordering is a real seniority proxy.
  const ladder = careerPath
    ? roles
        .filter((r) => r.career_path === careerPath)
        .sort((a, b) => a.required_competencies - b.required_competencies)
    : []

  const currentTarget = declared?.role || candidate.targetRole
  const currentIdx = ladder.findIndex((r) => r.role === currentTarget)

  return (
    <div className="space-y-4">
      {loading && <p className="py-6 text-center text-sm text-muted-foreground">Loading career data…</p>}

      {!loading && !matches && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800">
          Career data unavailable — the matchmaking endpoint did not respond.
        </p>
      )}

      {!loading && matches && !declared && (
        <p className="rounded-lg bg-sky-50 px-3 py-2 text-xs text-sky-800">
          <span className="font-semibold">{candidate.targetRole}</span> is not an open role configured for{" "}
          <span className="font-semibold">{candidate.businessUnit}</span>, so there is no baseline fit for it.
          Alternatives below are still ranked against the candidate's passport.
        </p>
      )}

      {declared && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4">
          <p className="font-display text-xs font-semibold uppercase tracking-wide text-indigo-800">
            Declared Role Fit
          </p>
          <div className="mt-1.5 flex items-baseline gap-2">
            <span className="font-display text-2xl font-bold text-indigo-700">{declared.fit_pct}%</span>
            <span className="text-sm font-semibold text-foreground">{declared.role}</span>
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {declared.verdict} · {declared.met?.length ?? 0} met · {declared.gaps?.length ?? 0} short
            {careerPath && ` · ${careerPath} track`}
          </p>
          {matches?.declared_slots && (
            <p className="mt-1 text-[11px] font-medium text-indigo-700">{matches.declared_slots.label}</p>
          )}
        </div>
      )}

      {ladder.length > 0 && (
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="font-display text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Career Progression Path — {careerPath}
          </p>
          <div className="mt-3 space-y-3">
            {ladder.map((r, i) => {
              const isCurrent = i === currentIdx
              const isPast = currentIdx >= 0 && i < currentIdx
              return (
                <div key={r.role} className="flex items-start gap-3 text-xs">
                  <span
                    className={cn(
                      "flex size-6 shrink-0 items-center justify-center rounded-full font-bold",
                      isCurrent
                        ? "bg-indigo-600 text-white"
                        : isPast
                          ? "bg-emerald-100 text-emerald-700"
                          : "bg-slate-100 text-slate-500",
                    )}
                  >
                    {i + 1}
                  </span>
                  <div>
                    <p className={cn("font-semibold", isCurrent ? "text-indigo-700" : "text-foreground")}>
                      {r.role}
                      {isCurrent && <span className="ml-1.5 text-[10px] uppercase">· current target</span>}
                    </p>
                    <p className="text-muted-foreground">{r.required_competencies} required competencies</p>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {matches && matches.matches?.length > 0 && (
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="font-display text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Alternative Career Fit Options
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            Roles scoring at least {matches.min_fit_pct}% against this candidate's passport.
          </p>
          <div className="mt-2 divide-y divide-border">
            {matches.matches.map((alt) => (
              <div key={alt.role} className="py-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-foreground">{alt.role}</p>
                    <p className="text-[11px] text-muted-foreground">
                      {alt.career_path} · {alt.verdict}
                    </p>
                  </div>
                  <span
                    className={cn(
                      "shrink-0 rounded-full px-2 py-0.5 text-xs font-bold",
                      alt.fit_pct >= 80
                        ? "bg-emerald-100 text-emerald-700"
                        : alt.fit_pct >= 60
                          ? "bg-sky-100 text-sky-700"
                          : "bg-amber-100 text-amber-800",
                    )}
                  >
                    {alt.fit_pct}%
                  </span>
                </div>
                {alt.gaps?.length > 0 && (
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    Short on:{" "}
                    {alt.gaps
                      .slice(0, 3)
                      .map((g) => `${g.competency} (needs L${g.need_level}, has L${g.have_level})`)
                      .join("; ")}
                    {alt.gaps.length > 3 && ` +${alt.gaps.length - 3} more`}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {matches?.recommended_opening && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
          <p className="font-display text-xs font-semibold uppercase tracking-wide text-emerald-800">
            Recommended Opening
          </p>
          <p className="mt-1 text-sm font-semibold text-foreground">
            {matches.recommended_opening.role} @ {matches.recommended_opening.bu} —{" "}
            {matches.recommended_opening.fit_pct}%
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            {(matches.recommended_opening.vacancies ?? 0) - (matches.recommended_opening.filled ?? 0)} of{" "}
            {matches.recommended_opening.vacancies} slots open
          </p>
          {matches.recommended_opening.summary && (
            <p className="mt-1.5 text-xs text-emerald-950">{matches.recommended_opening.summary}</p>
          )}
        </div>
      )}
    </div>
  )
}
