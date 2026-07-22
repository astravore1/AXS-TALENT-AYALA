import { cn } from "@/lib/utils"
import type { CompetencyTier } from "@/lib/types"

const TIER_STYLES: Record<CompetencyTier, { dot: string; badge: string; label: string }> = {
  Expert: {
    dot: "bg-emerald-500",
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
    label: "Expert",
  },
  Intermediate: {
    dot: "bg-sky-500",
    badge: "bg-sky-50 text-sky-700 border-sky-200",
    label: "Intermediate",
  },
  Beginner: {
    dot: "bg-amber-500",
    badge: "bg-amber-50 text-amber-700 border-amber-200",
    label: "Beginner",
  },
  "No Evidence": {
    dot: "bg-slate-400",
    badge: "bg-slate-100 text-slate-600 border-slate-200",
    label: "No Evidence",
  },
}

export function TierBadge({
  tier,
  score,
  className,
  showDot = true,
}: {
  tier: CompetencyTier
  score?: number
  className?: string
  showDot?: boolean
}) {
  const style = TIER_STYLES[tier] || TIER_STYLES["No Evidence"]
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap",
        style.badge,
        className,
      )}
    >
      {showDot && <span className={cn("size-1.5 rounded-full", style.dot)} aria-hidden />}
      {style.label}
      {typeof score === "number" && score > 0 && (
        <span className="font-medium opacity-70">· {score.toFixed(1)}</span>
      )}
    </span>
  )
}

export function SkillPill({ name, tier }: { name: string; tier: CompetencyTier }) {
  const style = TIER_STYLES[tier] || TIER_STYLES["No Evidence"]
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-medium",
        style.badge,
      )}
    >
      <span className={cn("size-1.5 rounded-full", style.dot)} aria-hidden />
      <span className="opacity-70">{tier || "No Evidence"}</span>
      <span className="font-semibold">{name}</span>
    </span>
  )
}
