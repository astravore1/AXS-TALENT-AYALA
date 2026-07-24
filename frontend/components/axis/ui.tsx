import { cn } from "@/lib/utils"
import type { PipelineStage } from "@/lib/types"

export function SectionCard({
  children,
  className,
}: {
  children: React.ReactNode
  className?: string
}) {
  return (
    <section
      className={cn(
        "rounded-2xl border border-border bg-card p-5 shadow-sm transition-all duration-200",
        className,
      )}
    >
      {children}
    </section>
  )
}

export function SectionHeader({
  title,
  subtitle,
  icon,
  action,
}: {
  title: string
  subtitle?: string
  icon?: React.ReactNode
  action?: React.ReactNode
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-3">
      <div className="flex items-center gap-2.5">
        {icon && (
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
            {icon}
          </span>
        )}
        <div>
          <h3 className="font-display text-base font-semibold text-foreground">{title}</h3>
          {subtitle && <p className="text-sm text-muted-foreground">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  )
}

/* Keys now match the backend status vocabulary. The old DIAGNOSTIC/READY keys
 * never matched a real status, so STAGE_STYLES[stage] and STAGE_LABELS[stage]
 * returned undefined for ASSESSING, TARGETING and DEPLOYMENT_READY — the badge
 * rendered unstyled with no text. */
const STAGE_STYLES: Record<PipelineStage, string> = {
  ASSESSING: "bg-sky-50 text-sky-700 border-sky-200",
  TARGETING: "bg-indigo-50 text-indigo-700 border-indigo-200",
  TRAINING: "bg-amber-50 text-amber-700 border-amber-200",
  DEPLOYMENT_READY: "bg-emerald-50 text-emerald-700 border-emerald-200",
  REDEPLOYED: "bg-violet-50 text-violet-700 border-violet-200",
}

const STAGE_LABELS: Record<PipelineStage, string> = {
  ASSESSING: "Assessing",
  TARGETING: "Targeting",
  TRAINING: "Training",
  DEPLOYMENT_READY: "Deployment Ready",
  REDEPLOYED: "Redeployed",
}

export function StageBadge({ stage }: { stage: PipelineStage }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide",
        STAGE_STYLES[stage],
      )}
    >
      {STAGE_LABELS[stage]}
    </span>
  )
}

export function ProgressBar({
  value,
  className,
  tone = "indigo",
}: {
  value: number
  className?: string
  tone?: "indigo" | "emerald" | "amber" | "sky"
}) {
  const tones: Record<string, string> = {
    indigo: "from-blue-500 to-indigo-600",
    emerald: "from-emerald-400 to-emerald-600",
    amber: "from-amber-400 to-amber-500",
    sky: "from-sky-400 to-sky-600",
  }
  return (
    <div className={cn("h-2 w-full overflow-hidden rounded-full bg-slate-100", className)}>
      <div
        className={cn("h-full rounded-full bg-gradient-to-r transition-all duration-500", tones[tone])}
        style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
      />
    </div>
  )
}

export function Avatar({ initials, className }: { initials: string; className?: string }) {
  return (
    <span
      className={cn(
        "flex size-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-blue-600 to-indigo-600 text-xs font-bold text-white shadow-sm",
        className,
      )}
    >
      {initials}
    </span>
  )
}
