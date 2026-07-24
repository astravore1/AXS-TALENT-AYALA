"use client"

import { useEffect, useRef, useState, useCallback } from "react"
import type { Candidate, Requisition } from "@/lib/types"
import {
  fetchLiveCandidates,
  fetchLiveRequisitions,
  fetchCandidateDetail,
  handleDeployCandidate,
  handleRunMatchmaking,
  handleUpskillReassess,
  handleMarkWeek,
  apiRequest,
} from "@/lib/data"
import { TopNav } from "@/components/axis/top-nav"
import { PipelineView } from "@/components/axis/pipeline-view"
import { AnalyticsView } from "@/components/axis/analytics-view"
import { AcademicView } from "@/components/axis/academic-view"
import { TalentDetailsDrawer } from "@/components/axis/talent-details-drawer"
import { RegisterTalentModal } from "@/components/axis/register-talent-modal"
import { OverrideModal } from "@/components/axis/override-modal"
import { RoiModal } from "@/components/axis/roi-modal"

export default function Page() {
  const [view, setView] = useState<"pipeline" | "analytics" | "academic">("pipeline")
  const [displayView, setDisplayView] = useState<"pipeline" | "analytics" | "academic">("pipeline")
  const [transitioning, setTransitioning] = useState(false)
  const pendingView = useRef<"pipeline" | "analytics" | "academic" | null>(null)

  const switchView = useCallback((next: "pipeline" | "analytics" | "academic") => {
    if (next === view && !transitioning) return
    pendingView.current = next
    setTransitioning(true)
    // After fade-out completes (200ms), swap the content
    setTimeout(() => {
      setDisplayView(next)
      setView(next)
      // Next frame: trigger fade-in
      requestAnimationFrame(() => {
        requestAnimationFrame(() => setTransitioning(false))
      })
    }, 200)
  }, [view, transitioning])
  const [candidates, setCandidates] = useState<Candidate[]>([])
  const [requisitions, setRequisitions] = useState<Requisition[]>([])
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null)
  const [detailsCandidate, setDetailsCandidate] = useState<Candidate | null>(null)
  const [overrideCandidateId, setOverrideCandidateId] = useState<string | undefined>()
  const [showRegister, setShowRegister] = useState(false)
  const [showOverride, setShowOverride] = useState(false)
  const [showRoi, setShowRoi] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const reloadData = async () => {
    const liveC = await fetchLiveCandidates()
    const liveR = await fetchLiveRequisitions()
    if (liveC.length > 0) setCandidates(liveC)
    if (liveR.length > 0) setRequisitions(liveR)
  }

  useEffect(() => {
    reloadData()
  }, [])

  const notify = (msg: string) => {
    setToast(msg)
    if (typeof window !== "undefined") {
      window.setTimeout(() => setToast(null), 3200)
    }
  }

  const openDetails = async (c: Candidate) => {
    setDetailsCandidate(c)
    setSelectedCandidateId(c.id)
    const detail = await fetchCandidateDetail(c.id)
    if (detail) {
      setCandidates((prev) =>
        prev.map((x) => (x.id === c.id ? ({ ...x, ...detail } as Candidate) : x)),
      )
      setDetailsCandidate((prev) => (prev && prev.id === c.id ? ({ ...prev, ...detail } as Candidate) : prev))
    }
  }

  const openOverride = (c?: Candidate) => {
    setOverrideCandidateId(c?.id)
    setShowOverride(true)
  }

  const deploy = async (c: Candidate) => {
    const res = await handleDeployCandidate(c.id)
    if (!res.ok) {
      notify(`⚠️ Could not deploy ${c.name} — ${res.detail}`)
      return
    }
    notify(`${c.name} deployed to ${c.businessUnit}.`)
    await reloadData()
  }

  const removeCandidate = async (c: Candidate) => {
    const res = await apiRequest(`/api/v1/ld/talents/${c.id}`, { method: "DELETE" })
    if (!res.ok) {
      notify(`⚠️ Could not delete ${c.name} — ${res.detail}`)
      return
    }
    setCandidates((prev) => prev.filter((x) => x.id !== c.id))
    notify(`${c.name} deleted from pipeline.`)
    await reloadData()
  }

  const runMatchmaking = async () => {
    notify("Running AI matchmaking across the talent pool…")
    const res = await handleRunMatchmaking()
    if (!res.ok) {
      notify(`⚠️ Matchmaking failed — ${res.detail}`)
      return
    }
    notify("Matchmaking complete — talent fits updated.")
    await reloadData()
  }

  const resetSimulation = async () => {
    notify("⏳ Resetting simulation — restoring all candidates to original state…")
    const reset = await apiRequest("/api/v1/ld/reset", { method: "POST" })
    if (!reset.ok) {
      notify(`⚠️ Reset failed — ${reset.detail}`)
      return
    }
    // Clear local state immediately so the UI feels instant
    setDetailsCandidate(null)
    setSelectedCandidateId(null)
    // Give the backend a moment to recompute passports then reload
    await new Promise((r) => setTimeout(r, 1200))
    await reloadData()
    notify("✅ Simulation reset! All candidates restored to their original baseline.")
  }

  const upskillCandidate = async (c: Candidate) => {
    notify(`Triggering AI Diagnostic & Routing Agent reassessment for ${c.name}…`)
    const result = await handleUpskillReassess(c.id)
    if (result.ok && result.readiness !== undefined) {
      const newScore = result.readiness
      notify(`✅ Reassessment complete! ${c.name}'s readiness score updated to ${newScore}%.`)
      setCandidates((prev) =>
        prev.map((x) => (x.id === c.id ? { ...x, readiness: newScore, evaluationStatus: "Current" as const } : x)),
      )
      setDetailsCandidate((prev) =>
        prev && prev.id === c.id ? { ...prev, readiness: newScore, evaluationStatus: "Current" as const } : prev,
      )
      await reloadData()
    } else {
      notify(`⚠️ Reassessment API call failed: ${result.message || "Check backend connection."}`)
    }
  }

  const markWeek = async (candidateId: string, week: number, newStatus?: "DONE" | "READY") => {
    let targetStatus: "DONE" | "READY" = "DONE"
    setCandidates((prev) =>
      prev.map((c) => {
        if (c.id !== candidateId) return c
        const pathway = c.pathway.map((w) => {
          if (w.week !== week) return w
          targetStatus = newStatus || (w.status === "DONE" ? "READY" : "DONE")
          return { ...w, status: targetStatus as const }
        })
        return {
          ...c,
          pathway,
          evaluationStatus: "Outdated - Needs Re-run" as const,
        }
      }),
    )

    const res = await handleMarkWeek(candidateId, week, targetStatus)
    if (!res.ok) {
      notify(`⚠️ Could not update week ${week} — ${res.detail}`)
      await reloadData()
      return
    }

    const targetIsDone = targetStatus === "DONE"
    notify(
      targetIsDone
        ? `Week ${week} marked accomplished. Click 'Upskill / Reassess' to run AI re-evaluation & update readiness.`
        : `Week ${week} status reverted — profile updated.`
    )
  }

  const liveDetails = detailsCandidate
    ? candidates.find((c) => c.id === detailsCandidate.id) ?? detailsCandidate
    : null

  return (
    <div className="min-h-screen bg-background">
      <TopNav
        activeView={view}
        onViewChange={switchView}
        candidates={candidates}
        selectedCandidateId={selectedCandidateId}
        onSelectCandidate={(id) => {
          setSelectedCandidateId(id)
          const c = candidates.find((x) => x.id === id)
          if (c) openDetails(c)
        }}
        onRegister={() => setShowRegister(true)}
        onOpenRoi={() => setShowRoi(true)}
        onReset={resetSimulation}
      />

      <main
        className="mx-auto max-w-[1600px] px-4 py-6"
        style={{
          opacity: transitioning ? 0 : 1,
          transform: transitioning ? "translateY(10px)" : "translateY(0)",
          transition: "opacity 200ms ease, transform 200ms ease",
        }}
      >
        {displayView === "pipeline" && (
          <PipelineView
            candidates={candidates}
            requisitions={requisitions}
            onViewDetails={openDetails}
            onOverride={(c) => openOverride(c)}
            onDeploy={deploy}
            onDelete={removeCandidate}
            onRunMatchmaking={runMatchmaking}
          />
        )}
        {displayView === "analytics" && <AnalyticsView candidates={candidates} />}
        {displayView === "academic" && (
          <AcademicView onPropose={(course) => notify(`Realignment proposed for ${course}.`)} />
        )}
      </main>

      <TalentDetailsDrawer
        candidate={liveDetails}
        open={!!liveDetails}
        onClose={() => setDetailsCandidate(null)}
        onUpskill={upskillCandidate}
        onBypass={(c) => {
          setDetailsCandidate(null)
          openOverride(c)
        }}
        onMarkWeek={markWeek}
      />

      <RegisterTalentModal
        open={showRegister}
        onClose={() => {
          setShowRegister(false)
          reloadData()
        }}
      />

      <OverrideModal
        open={showOverride}
        candidates={candidates}
        presetCandidateId={overrideCandidateId}
        onSuccess={async () => {
          await reloadData()
          notify("✅ Pathway override successfully applied! Readiness & pathway updated.")
        }}
        onClose={() => {
          setShowOverride(false)
          setOverrideCandidateId(undefined)
          reloadData()
        }}
      />

      <RoiModal open={showRoi} onClose={() => setShowRoi(false)} candidates={candidates} />

      {/* Floating notification toast */}
      {toast && (
        <div className="fixed top-5 right-5 z-[100] flex max-w-md items-center gap-2 rounded-xl bg-slate-900/95 px-4 py-3 text-xs font-semibold text-white shadow-2xl backdrop-blur-md transition-all duration-300 animate-in fade-in slide-in-from-top-2 border border-slate-700/50">
          {toast}
        </div>
      )}
    </div>
  )
}
