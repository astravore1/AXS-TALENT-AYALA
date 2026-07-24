"use client"

import { useCallback, useEffect, useState } from "react"
import { Library, TrendingUp, TriangleAlert, Grid3x3, Wrench, CheckCircle2 } from "lucide-react"
import { cn } from "@/lib/utils"
import { fetchIPeopleData, proposeCurriculumUpdate, type IPeopleData } from "@/lib/data"
import { SectionCard, SectionHeader } from "./ui"

function heatColor(value: number) {
  if (value >= 80) return "bg-emerald-500 text-white"
  if (value >= 60) return "bg-amber-400 text-amber-950"
  return "bg-red-500 text-white"
}

/**
 * ROUND 1.2 — this view previously contained ZERO fetch calls. It rendered the
 * ACADEMIC_KPIS / ACADEMIC_BUS / ACADEMIC_COURSES / CURRICULUM_GAPS constants,
 * and "Propose Realignment" only fired a local toast.
 *
 * It now reads GET /ipeople/data and posts to /ipeople/propose. Note the
 * endpoint takes `gap_id` (e.g. "GAP001") — the old call sent a course name,
 * which would have been rejected with a 422 had it ever been wired up.
 */
export function AcademicView({ onPropose }: { onPropose: (course: string) => void }) {
  const [data, setData] = useState<IPeopleData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState<string | null>(null)
  const [proposed, setProposed] = useState<Set<string>>(new Set())

  const load = useCallback(async () => {
    setLoading(true)
    const d = await fetchIPeopleData()
    if (!d) setError("Could not load curriculum data. Is the backend running?")
    else {
      setData(d)
      setError(null)
      setProposed(new Set((d.proposals || []).map((p: any) => p.gap_id || p.id).filter(Boolean)))
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const propose = async (gapId: string, course: string) => {
    setPending(gapId)
    const res = await proposeCurriculumUpdate(gapId)
    setPending(null)
    if (!res.ok) {
      setError(`Proposal failed — ${res.detail}`)
      return
    }
    setError(null)
    setProposed((prev) => new Set(prev).add(gapId))
    onPropose(course)
    await load()
  }

  // Business-unit columns are derived from the matrix itself rather than a
  // hardcoded list, so adding a BU on the backend shows up automatically.
  const buColumns = data?.matrix?.length
    ? Object.keys(data.matrix[0]).filter((k) => k !== "track")
    : []

  const kpis = data
    ? [
        { label: "Courses Tracked", value: String(data.metrics.courses_tracked), icon: Library },
        { label: "Avg Industry Alignment", value: `${data.metrics.avg_coverage}%`, icon: TrendingUp },
        { label: "Needs Realignment", value: `${data.metrics.needs_realignment} Courses`, icon: TriangleAlert },
      ]
    : []

  return (
    <div className="space-y-6">
      {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-semibold text-red-700">⚠️ {error}</p>}

      {loading && <p className="py-6 text-center text-sm text-muted-foreground">Loading curriculum data…</p>}

      {data && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {kpis.map((kpi) => {
              const Icon = kpi.icon
              return (
                <div
                  key={kpi.label}
                  className="flex items-center gap-4 rounded-2xl border border-border bg-card p-5 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lg"
                >
                  <span className="flex size-11 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                    <Icon className="size-5" />
                  </span>
                  <div>
                    <p className="font-display text-2xl font-bold text-foreground">{kpi.value}</p>
                    <p className="text-xs font-medium text-muted-foreground">{kpi.label}</p>
                  </div>
                </div>
              )
            })}
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <SectionCard className="lg:col-span-2">
              <SectionHeader
                title="Program Alignment Heatmap"
                subtitle="Academic tracks mapped to industry business units"
                icon={<Grid3x3 className="size-4" />}
                action={
                  <div className="hidden items-center gap-3 text-[11px] font-medium text-muted-foreground sm:flex">
                    <span className="flex items-center gap-1.5">
                      <span className="size-2.5 rounded bg-emerald-500" />
                      &gt;80%
                    </span>
                    <span className="flex items-center gap-1.5">
                      <span className="size-2.5 rounded bg-amber-400" />
                      60–79%
                    </span>
                    <span className="flex items-center gap-1.5">
                      <span className="size-2.5 rounded bg-red-500" />
                      &lt;60%
                    </span>
                  </div>
                }
              />
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px] border-separate border-spacing-1">
                  <thead>
                    <tr>
                      <th className="w-44 text-left text-xs font-semibold text-muted-foreground" />
                      {buColumns.map((bu) => (
                        <th key={bu} className="px-1 pb-2 text-center text-[11px] font-semibold text-muted-foreground">
                          {bu}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.matrix.map((row) => (
                      <tr key={String(row.track)}>
                        <td className="pr-3 text-left text-xs font-semibold text-foreground">{String(row.track)}</td>
                        {buColumns.map((bu) => {
                          const value = Number(row[bu] ?? 0)
                          return (
                            <td key={bu} className="p-0.5">
                              <div
                                className={cn(
                                  "flex h-11 items-center justify-center rounded-lg text-xs font-bold transition-transform duration-200 hover:scale-105",
                                  heatColor(value),
                                )}
                                title={`${row.track} → ${bu}: ${value}%`}
                              >
                                {value}
                              </div>
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </SectionCard>

            <SectionCard>
              <SectionHeader
                title="Urgent Curriculum Gaps"
                subtitle="Priority realignment queue"
                icon={<TriangleAlert className="size-4" />}
              />
              <div className="space-y-3">
                {data.urgent_gaps.length === 0 && (
                  <p className="text-xs text-muted-foreground">No gaps flagged for realignment.</p>
                )}
                {data.urgent_gaps.map((gap) => {
                  const done = proposed.has(gap.id)
                  return (
                    <div
                      key={gap.id}
                      className={cn(
                        "rounded-xl border p-3 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-sm",
                        done ? "border-emerald-200 bg-emerald-50/60" : "border-red-200 bg-red-50/60",
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-sm font-semibold text-foreground">{gap.course}</p>
                        <span
                          className={cn(
                            "rounded-full px-2 py-0.5 text-xs font-bold",
                            done ? "bg-emerald-100 text-emerald-700" : "bg-red-100 text-red-700",
                          )}
                        >
                          {gap.coverage}%
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-muted-foreground">
                        <span className="font-semibold text-foreground">{gap.track}</span> → {gap.bu_target}
                      </p>
                      <p className="mt-0.5 text-xs text-muted-foreground">Missing: {gap.skills_missing}</p>
                      <button
                        onClick={() => propose(gap.id, gap.course)}
                        disabled={pending === gap.id || done}
                        className={cn(
                          "mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold shadow-sm transition-all duration-200 active:scale-95 disabled:opacity-70",
                          done
                            ? "bg-emerald-600 text-white"
                            : "bg-gradient-to-r from-blue-600 to-indigo-600 text-white hover:-translate-y-0.5 hover:shadow-md",
                        )}
                      >
                        {done ? <CheckCircle2 className="size-3.5" /> : <Wrench className="size-3.5" />}
                        {done ? "Realignment Proposed" : pending === gap.id ? "Submitting…" : "Propose Realignment"}
                      </button>
                    </div>
                  )
                })}
              </div>
            </SectionCard>
          </div>

          {data.proposals?.length > 0 && (
            <SectionCard>
              <SectionHeader
                title="Submitted Proposals"
                subtitle="Realignment requests sent to the academic partner"
                icon={<CheckCircle2 className="size-4" />}
              />
              <div className="space-y-2">
                {data.proposals.map((p: any, i: number) => (
                  <div key={i} className="rounded-lg border border-border bg-muted/30 p-2.5 text-xs">
                    <span className="font-semibold text-foreground">{p.course || p.gap_id}</span>
                    {p.status && <span className="ml-2 text-muted-foreground">— {p.status}</span>}
                    {p.recommendation && <p className="mt-1 text-muted-foreground">{p.recommendation}</p>}
                  </div>
                ))}
              </div>
            </SectionCard>
          )}
        </>
      )}
    </div>
  )
}
