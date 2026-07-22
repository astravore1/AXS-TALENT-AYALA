"use client"

import { Library, TrendingUp, TriangleAlert, Grid3x3, Wrench } from "lucide-react"
import { cn } from "@/lib/utils"
import { ACADEMIC_KPIS, ACADEMIC_BUS, ACADEMIC_COURSES, CURRICULUM_GAPS } from "@/lib/data"
import { SectionCard, SectionHeader } from "./ui"

const KPI_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  library: Library,
  "trending-up": TrendingUp,
  "triangle-alert": TriangleAlert,
}

function heatColor(value: number) {
  if (value >= 80) return "bg-emerald-500 text-white"
  if (value >= 60) return "bg-amber-400 text-amber-950"
  return "bg-red-500 text-white"
}

export function AcademicView({ onPropose }: { onPropose: (course: string) => void }) {
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {ACADEMIC_KPIS.map((kpi) => {
          const Icon = KPI_ICONS[kpi.icon]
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
            subtitle="University degrees mapped to industry business units"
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
                  {ACADEMIC_BUS.map((bu) => (
                    <th key={bu} className="px-1 pb-2 text-center text-[11px] font-semibold text-muted-foreground">
                      {bu}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ACADEMIC_COURSES.map((course) => (
                  <tr key={course.degree}>
                    <td className="pr-3 text-left text-xs font-semibold text-foreground">{course.degree}</td>
                    {ACADEMIC_BUS.map((bu) => {
                      const value = course.units[bu]
                      return (
                        <td key={bu} className="p-0.5">
                          <div
                            className={cn(
                              "flex h-11 items-center justify-center rounded-lg text-xs font-bold transition-transform duration-200 hover:scale-105",
                              heatColor(value),
                            )}
                            title={`${course.degree} → ${bu}: ${value}%`}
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
            {CURRICULUM_GAPS.map((gap) => (
              <div
                key={gap.course}
                className="rounded-xl border border-red-200 bg-red-50/60 p-3 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-sm"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-foreground">{gap.course}</p>
                  <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-bold text-red-700">
                    {gap.alignment}%
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">{gap.note}</p>
                <button
                  onClick={() => onPropose(gap.course)}
                  className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95"
                >
                  <Wrench className="size-3.5" />
                  Propose Realignment
                </button>
              </div>
            ))}
          </div>
        </SectionCard>
      </div>
    </div>
  )
}
