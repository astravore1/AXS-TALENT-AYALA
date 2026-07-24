"use client"

import { useState } from "react"
import { FileText, FileUp, Sparkles, Wand2, Loader2, CircleCheck } from "lucide-react"
import { cn } from "@/lib/utils"
import type { SkillBadge } from "@/lib/types"
import { Modal } from "./modal"
import { SkillPill } from "./tier-badge"
import { handleRegisterCandidate, handleExtractCv } from "@/lib/data"

export function RegisterTalentModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [mode, setMode] = useState<"ai" | "offline">("ai")
  const [cvFile, setCvFile] = useState<File | null>(null)
  const [transcriptFile, setTranscriptFile] = useState<File | null>(null)
  const [extracting, setExtracting] = useState(false)
  const [extracted, setExtracted] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [form, setForm] = useState({
    name: "",
    businessUnit: "Telecom BU",
    role: "Data Scientist",
    academicRecords: "",
    certifications: "",
    skills: [] as SkillBadge[]
  })

  const reset = () => {
    setCvFile(null)
    setTranscriptFile(null)
    setExtracted(false)
    setExtracting(false)
    setSubmitting(false)
    setError(null)
    setForm({
      name: "",
      businessUnit: "Telecom BU",
      role: "Data Scientist",
      academicRecords: "",
      certifications: "",
      skills: []
    })
  }

  const extract = async () => {
    if (!cvFile && !transcriptFile) {
      setError("Please select a CV or Transcript PDF file first.")
      return
    }
    setError(null)
    setExtracting(true)

    try {
      const result = await handleExtractCv(cvFile, transcriptFile, mode)
      setExtracting(false)
      if (result) {
        setExtracted(true)

        // Parse academic records string cleanly
        const acadList = result.academic_records || []
        const acadStr = acadList.map((r: any) => (typeof r === "string" ? r : `${r.course || "Course"}: ${r.grade || "Passed"}`)).join(", ")

        // Parse certifications string cleanly (avoid [object Object])
        const certList = result.certifications || []
        const certStr = certList.map((c: any) => (typeof c === "string" ? c : `${c.skill || c.name || "Skill"} (Score: ${c.score ?? 4.0})`)).join(", ")

        // Parse Skill Badges for form preview
        const extractedSkills: SkillBadge[] = certList.map((c: any) => {
          if (typeof c === "string") {
            const skillName = c.split(":")[0].trim()
            return { name: skillName || c, tier: "Intermediate" as const }
          }
          const skillName = c.skill || c.name || "Skill"
          const score = c.score ?? 3.5
          const tier = score >= 3.5 ? ("Expert" as const) : ("Intermediate" as const)
          return { name: skillName, tier }
        })

        setForm({
          name: result.name || "Extracted Talent",
          businessUnit: result.target_bu || "Telecom BU",
          role: result.target_role || "Data Scientist",
          academicRecords: acadStr,
          certifications: certStr,
          skills: extractedSkills.length > 0 ? extractedSkills : [
            { name: "Python", tier: "Expert" },
            { name: "SQL", tier: "Intermediate" }
          ]
        })
      }
    } catch (err: any) {
      setExtracting(false)
      setError(err.message || "Failed to extract CV/TOR data. Please check PDF file.")
    }
  }

  const submit = async () => {
    setSubmitting(true)
    setError(null)
    const res = await handleRegisterCandidate(form)
    setSubmitting(false)
    if (!res.ok) {
      // The modal used to close on failure and report nothing. It now stays
      // open with the backend's validation message (e.g. an out-of-range
      // grade or score) so the input can be corrected.
      setError(res.detail)
      return
    }
    reset()
    onClose()
  }

  return (
    <Modal
      open={open}
      onClose={() => {
        reset()
        onClose()
      }}
      title="Register Talent"
      subtitle="Dual CV & Transcript (TOR) intake"
      icon={<FileText className="size-5" />}
      size="lg"
      footer={
        <>
          <button
            onClick={() => {
              reset()
              onClose()
            }}
            className="rounded-lg px-3.5 py-2 text-sm font-semibold text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={!extracted || submitting}
            className="flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3.5 py-2 text-sm font-semibold text-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md active:scale-95 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? <Loader2 className="size-4 animate-spin" /> : <CircleCheck className="size-4" />}
            Register &amp; Execute Assessment
          </button>
        </>
      }
    >
      {error && (
        <div className="mb-3 rounded-lg bg-red-50 p-3 text-xs font-semibold text-red-700 border border-red-200">
          ⚠️ {error}
        </div>
      )}

      {/* Dropzones */}
      <div className="grid gap-3 sm:grid-cols-2">
        <Dropzone
          label="Candidate CV / Resume"
          hint="PDF up to 10MB"
          file={cvFile}
          onSelect={(f) => setCvFile(f)}
        />
        <Dropzone
          label="Transcript of Records (TOR)"
          hint="PDF up to 10MB"
          file={transcriptFile}
          onSelect={(f) => setTranscriptFile(f)}
        />
      </div>

      {/* Mode toggle */}
      <div className="mt-4 flex items-center gap-2">
        <div className="flex rounded-lg bg-muted p-1">
          <button
            type="button"
            onClick={() => setMode("ai")}
            className={cn(
              "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-all duration-200",
              mode === "ai" ? "bg-card text-indigo-700 shadow-sm" : "text-muted-foreground",
            )}
          >
            <Sparkles className="size-3.5" />
            AI Extractor
          </button>
          <button
            type="button"
            onClick={() => setMode("offline")}
            className={cn(
              "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-all duration-200",
              mode === "offline" ? "bg-card text-indigo-700 shadow-sm" : "text-muted-foreground",
            )}
          >
            Offline Parser
          </button>
        </div>
        <button
          type="button"
          onClick={extract}
          disabled={extracting}
          className="ml-auto flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white transition-all duration-200 hover:bg-slate-800 active:scale-95 disabled:opacity-70"
        >
          {extracting ? <Loader2 className="size-4 animate-spin" /> : <Wand2 className="size-4" />}
          {extracting ? "Extracting…" : "Extract & Auto-Fill"}
        </button>
      </div>

      {/* Review form */}
      <div
        className={cn(
          "mt-4 rounded-xl border p-4 transition-all duration-300",
          extracted ? "border-indigo-200 bg-indigo-50/40" : "border-dashed border-border bg-muted/30",
        )}
      >
        {!extracted ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            Auto-filled review form appears here after PDF extraction.
          </p>
        ) : (
          <div className="animate-fade-in space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Candidate Name" value={form.name} onChange={(v) => setForm({ ...form, name: v })} />
              <Field label="Target BU" value={form.businessUnit} onChange={(v) => setForm({ ...form, businessUnit: v })} />
              <Field label="Target Role" value={form.role} onChange={(v) => setForm({ ...form, role: v })} />
            </div>
            <div>
              <Field
                label="Extracted Academic Course Records (Grade String)"
                value={form.academicRecords}
                onChange={(v) => setForm({ ...form, academicRecords: v })}
              />
            </div>
            <div>
              <Field
                label="Extracted Certifications & Skill Scores"
                value={form.certifications}
                onChange={(v) => setForm({ ...form, certifications: v })}
              />
            </div>
            {form.skills.length > 0 && (
              <div>
                <p className="mb-1.5 text-xs font-semibold text-foreground">Extracted Skill Badges</p>
                <div className="flex flex-wrap gap-1.5">
                  {form.skills.map((s, idx) => (
                    <SkillPill key={idx} name={s.name} tier={s.tier} />
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  )
}

function Dropzone({
  label,
  hint,
  file,
  onSelect
}: {
  label: string
  hint: string
  file: File | null
  onSelect: (f: File | null) => void
}) {
  return (
    <label className="flex cursor-pointer flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed border-border bg-muted/30 p-5 text-center transition-all duration-200 hover:border-indigo-300 hover:bg-indigo-50/40">
      <span className="flex size-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
        <FileUp className="size-5" />
      </span>
      <span className="text-sm font-semibold text-foreground">{label}</span>
      <span className="text-xs text-muted-foreground">{file ? file.name : hint}</span>
      <input
        type="file"
        accept="application/pdf"
        className="hidden"
        onChange={(e) => onSelect(e.target.files?.[0] ?? null)}
      />
    </label>
  )
}

function Field({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <div>
      <label className="mb-1 block text-xs font-semibold text-foreground">{label}</label>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm outline-none transition-colors focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
      />
    </div>
  )
}
