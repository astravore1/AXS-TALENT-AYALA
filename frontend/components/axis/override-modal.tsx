"use client"

import { useState, useEffect } from "react"
import { Settings2, ChevronDown, Loader2, ShieldCheck } from "lucide-react"
import type { Candidate } from "@/lib/types"
import { Modal } from "./modal"
import { handleBypassOverride, toOverrideAction, fetchCandidateDetail } from "@/lib/data"
import type { LearningWeek } from "@/lib/types"

export function OverrideModal({
  open,
  onClose,
  onSuccess,
  candidates,
  presetCandidateId,
}: {
  open: boolean
  onClose: () => void
  onSuccess?: () => void
  candidates: Candidate[]
  presetCandidateId?: string
}) {
  const [candidateId, setCandidateId] = useState(presetCandidateId ?? candidates[0]?.id ?? "")
  const [week, setWeek] = useState<number | "">(1)
  const [action, setAction] = useState("Bypass Module & Mark Mastered")
  const [notes, setNotes] = useState("")
  const [applying, setApplying] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pathway, setPathway] = useState<LearningWeek[]>([])
  const [loadingPathway, setLoadingPathway] = useState(false)

  useEffect(() => {
    if (presetCandidateId) setCandidateId(presetCandidateId)
  }, [presetCandidateId, open])

  const selected = candidates.find((c) => c.id === candidateId) ?? candidates[0]
  const pathwayModules = (selected?.pathway && selected.pathway.length > 0) ? selected.pathway : pathway

  useEffect(() => {
    if (pathwayModules.length > 0) {
      setWeek(pathwayModules[0].week)
    }
  }, [candidateId, open, pathwayModules.length])

  // Fallback: If selected candidate pathway is empty, fetch from detail endpoint
  useEffect(() => {
    if (!open || !candidateId || (selected?.pathway && selected.pathway.length > 0)) return
    let cancelled = false
    setLoadingPathway(true)
    setError(null)
    fetchCandidateDetail(candidateId)
      .then((detail) => {
        if (cancelled) return
        const weeks = detail?.pathway ?? []
        setPathway(weeks)
        if (weeks.length > 0) setWeek(weeks[0].week)
      })
      .finally(() => !cancelled && setLoadingPathway(false))
    return () => {
      cancelled = true
    }
  }, [candidateId, open, selected?.pathway])

  const apply = async () => {
    if (week === "") {
      setError("Select a module first.")
      return
    }
    setApplying(true)
    setError(null)
    const res = await handleBypassOverride({
      candidateId,
      week: Number(week),
      action: toOverrideAction(action),
      notes,
    })
    setApplying(false)
    if (!res.ok) {
      setError(res.detail)
      return
    }
    setNotes("")
    if (onSuccess) onSuccess()
    onClose()
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Override Learning Path"
      subtitle="L&D Admin — manual intervention"
      icon={<Settings2 className="size-5" />}
      size="md"
      footer={
        <>
          <button
            onClick={onClose}
            className="rounded-lg px-3.5 py-2 text-sm font-semibold text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            Cancel
          </button>
          <button
            onClick={apply}
            disabled={applying}
            className="flex items-center gap-1.5 rounded-lg bg-amber-500 px-3.5 py-2 text-sm font-semibold text-amber-950 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:bg-amber-400 hover:shadow-md active:scale-95 disabled:opacity-70"
          >
            {applying ? <Loader2 className="size-4 animate-spin" /> : <ShieldCheck className="size-4" />}
            Apply Override
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <SelectField label="Candidate" value={candidateId} onChange={setCandidateId}>
          {candidates.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} — {c.targetRole}
            </option>
          ))}
        </SelectField>

        <SelectField
          label="Target Module"
          value={week === "" ? "" : String(week)}
          onChange={(v) => setWeek(v === "" ? "" : Number(v))}
        >
          {pathwayModules.length === 0 && (
            <option value="">
              {loadingPathway ? "Loading modules…" : "Select a module…"}
            </option>
          )}
          {pathwayModules.map((w) => (
            <option key={w.week} value={String(w.week)}>
              Week {w.week} · {w.title} ({w.status})
            </option>
          ))}
        </SelectField>

        <SelectField label="Action" value={action} onChange={setAction}>
          {/* These two map to the backend literals BYPASS and ADD.
              "Force Re-assessment" was removed: override_pathway has no such
              action, so it silently behaved as a bypass. Use the profile's
              Upskill / Reassess button for that instead. */}
          <option>Bypass Module &amp; Mark Mastered</option>
          <option>Reset Module Progress</option>
        </SelectField>

        <div>
          <label className="mb-1 block text-xs font-semibold text-foreground">Operational Notes</label>
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={3}
            placeholder="Document the rationale for this manual override…"
            className="w-full resize-none rounded-lg border border-border bg-card px-3 py-2 text-sm outline-none transition-colors focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
          />
        </div>

        {error && (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-semibold text-red-700">
            Override failed — {error}
          </p>
        )}
      </div>
    </Modal>
  )
}

function SelectField({
  label,
  value,
  onChange,
  children,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  children: React.ReactNode
}) {
  return (
    <div>
      <label className="mb-1 block text-xs font-semibold text-foreground">{label}</label>
      <div className="relative">
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-full appearance-none rounded-lg border border-border bg-card py-2 pl-3 pr-9 text-sm outline-none transition-colors focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
        >
          {children}
        </select>
        <ChevronDown className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
      </div>
    </div>
  )
}
