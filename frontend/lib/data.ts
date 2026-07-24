import type {
  AcademicCourse,
  Candidate,
  CurriculumGap,
  KpiCard,
  PipelineStep,
  Requisition,
  ROIMetrics,
  Competency,
  CompetencyTier,
  LearningWeek,
  WeekStatus,
  PipelineStage
} from "./types"

/* ---------------------------------------------------------------------------
 * ROUND 0.2 — honest API results.
 *
 * Every handler in this file used to be:
 *
 *     try { const res = await fetch(...); if (res.ok) return { ok: true } }
 *     catch (e) { console.warn(e) }
 *     return { ok: true }              // <-- unconditional success
 *
 * A 422, a 500 and a dead backend were all indistinguishable from success, so
 * the UI toasted "applied" while nothing had happened. That is why the pathway
 * override looked like it "did nothing" instead of returning a 422.
 *
 * apiRequest() below returns the real outcome, including the FastAPI `detail`
 * string, so callers can surface it.
 * ------------------------------------------------------------------------ */
export type ApiResult<T = any> =
  | { ok: true; data: T }
  | { ok: false; status: number | null; detail: string }

function describeError(status: number | null, body: any): string {
  const d = body?.detail
  if (typeof d === "string") return d
  // FastAPI validation errors arrive as an array of {loc, msg, type}.
  if (Array.isArray(d)) {
    return d
      .map((e: any) => `${(e.loc || []).slice(1).join(".") || "body"}: ${e.msg}`)
      .join("; ")
  }
  return status ? `HTTP ${status}` : "Backend unreachable"
}

export async function apiRequest<T = any>(url: string, init?: RequestInit): Promise<ApiResult<T>> {
  if (typeof window === "undefined") {
    return { ok: false, status: null, detail: "Called during server render" }
  }
  let res: Response
  try {
    res = await fetch(url, init)
  } catch (e: any) {
    console.error(`[AXIS] network error on ${url}:`, e)
    return { ok: false, status: null, detail: e?.message || "Backend unreachable" }
  }

  let body: any = null
  try {
    body = await res.json()
  } catch {
    /* endpoint returned no JSON body (or an SSE stream) */
  }

  if (!res.ok) {
    const detail = describeError(res.status, body)
    console.error(`[AXIS] ${init?.method || "GET"} ${url} failed: ${res.status} — ${detail}`)
    return { ok: false, status: res.status, detail }
  }
  return { ok: true, data: body as T }
}

function postJson(url: string, payload: unknown): Promise<ApiResult> {
  return apiRequest(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })
}


/* ===========================================================================
 * ROUND 1 — live data fetchers.
 *
 * The ledger, analytics and academic views rendered hardcoded constants from
 * this file and never called the API at all. Every endpoint below already
 * worked and returned real data; it simply was not wired up.
 * ======================================================================== */

export interface LedgerRates {
  recruitment_cost_php: number
  module_hours: number
  hourly_rate_php: number
  platform_cost_php: number
}

export interface LedgerCompetencyRow {
  competency: string
  basis: "asserted" | "evidenced"
  value_php: number
}

export interface LedgerModule {
  week: number
  topic: string
  status: string
  module_value_php: number
  competency_count: number
  value_per_competency_php: number
  asserted_php: number
  evidenced_php: number
  competencies: LedgerCompetencyRow[]
}

export interface LedgerCandidate {
  id: string
  name: string
  role: string
  target_bu: string
  status: string
  redeployed: boolean
  recruitment_php: number
  modules_completed: number
  asserted_competencies: number
  evidenced_competencies: number
  asserted_php: number
  evidenced_php: number
  training_php: number
  total_php: number
  modules: LedgerModule[]
}

export interface LedgerTotals {
  redeployed_count: number
  recruitment_php: number
  modules_completed: number
  asserted_competencies: number
  evidenced_competencies: number
  asserted_php: number
  evidenced_php: number
  training_php: number
  gross_savings_php: number
  platform_cost_php: number
  net_savings_php: number
  roi_percentage: number
}

export interface LedgerData {
  rates: LedgerRates
  module_value_php: number
  totals: LedgerTotals
  candidates: LedgerCandidate[]
}

/** Full per-candidate cost attribution. Backs the ROI modal. */
export async function fetchLedger(): Promise<LedgerData | null> {
  const res = await apiRequest<LedgerData>("/api/v1/ld/ledger/explain")
  return res.ok ? res.data : null
}

export async function fetchLedgerSettings(): Promise<{ rates: LedgerRates; defaults: LedgerRates } | null> {
  const res = await apiRequest<{ rates: LedgerRates; defaults: LedgerRates }>("/api/v1/ld/ledger/settings")
  return res.ok ? res.data : null
}

/** Persists cost assumptions. Backend rejects negatives and a zero platform cost. */
export function saveLedgerSettings(rates: Partial<LedgerRates>): Promise<ApiResult> {
  return postJson("/api/v1/ld/ledger/settings", rates)
}

export function resetLedgerSettings(): Promise<ApiResult> {
  return apiRequest("/api/v1/ld/ledger/settings/reset", { method: "POST" })
}

export interface AnalyticsData {
  recruitment_savings_php: number
  training_savings_php: number
  total_savings_php: number
  budget_spent_php: number
  roi_percentage: number
  ledger_summary: Record<string, number>
  compliance_drift_logs: { timestamp: string; bu: string; alert_level: string; message: string }[]
  projected_requirements: { bu: string; role: string; current: number; projected_q3: number; projected_q4: number }[]
}

export async function fetchAnalytics(): Promise<AnalyticsData | null> {
  const res = await apiRequest<AnalyticsData>("/api/v1/ld/analytics")
  return res.ok ? res.data : null
}

export interface MetricsData {
  deployment_ready: number
  in_training: number
  redeployed: number
  avg_sprint_days: number
  funnel: Record<string, number>
}

export async function fetchMetrics(): Promise<MetricsData | null> {
  const res = await apiRequest<MetricsData>("/api/v1/ld/metrics")
  return res.ok ? res.data : null
}

export interface IPeopleGap {
  id: string
  course: string
  coverage: number
  bu_target: string
  skills_missing: string
  status: string
  track: string
}

export interface IPeopleData {
  metrics: { courses_tracked: number; avg_coverage: number; rising_demand: number; needs_realignment: number }
  matrix: Record<string, string | number>[]
  urgent_gaps: IPeopleGap[]
  proposals: any[]
}

export async function fetchIPeopleData(): Promise<IPeopleData | null> {
  const res = await apiRequest<IPeopleData>("/api/v1/ipeople/data")
  return res.ok ? res.data : null
}

/** NOTE: the endpoint takes `gap_id` (e.g. "GAP001"), not a course name. */
export function proposeCurriculumUpdate(gapId: string): Promise<ApiResult> {
  return postJson("/api/v1/ipeople/propose", { gap_id: gapId })
}

export interface RoleFit {
  role: string
  career_path: string
  fit: number
  fit_pct: number
  verdict: string
  met: { competency: string; have_level: number; need_level: number }[]
  gaps: {
    competency: string
    have_level: number
    need_level: number
    levels_short: number
    target_expectation?: string
    evidence?: string
  }[]
  summary?: string
  bu?: string
  vacancies?: number
  filled?: number
}

export interface CompanyMatches {
  talent_id: string
  talent_name: string
  company: string
  declared_role: string
  declared_fit: RoleFit | null
  matches: RoleFit[]
  min_fit_pct: number
  mode: string
  reason?: string
  note?: string
  declared_slots?: { has_req: boolean; open: number; total: number; full: boolean; tone: string; label: string }
  recommended_opening?: RoleFit & { bu: string; vacancies: number; filled: number }
}

/** Ranked alternative roles + the declared-role fit. Powers the Career Simulator. */
export async function fetchCompanyMatches(talentId: string, topN = 3): Promise<CompanyMatches | null> {
  const res = await apiRequest<CompanyMatches>(`/api/v1/ld/talents/${talentId}/company_matches?top_n=${topN}`)
  return res.ok ? res.data : null
}

export interface PsfRole {
  role: string
  career_path: string
  required_competencies: number
}

/** All 31 PSF roles with their career path. Used to build the progression ladder. */
export async function fetchPsfRoles(): Promise<PsfRole[]> {
  const res = await apiRequest<{ count: number; roles: PsfRole[] }>("/api/v1/psf/roles")
  return res.ok ? res.data.roles || [] : []
}

export interface RequisitionIngestItem {
  bu_name: string
  role: string
  essential_skills: string[]
  active_vacancies: number
}

/* The scraper posted { url, keywords }; POST /ld/jobs/ingest expects a LIST of
 * requisition objects, so it returned 422 on every run and the error was
 * swallowed. Until a URL-scraping endpoint exists (services/vacancy_scraper.py
 * is written but unrouted), the UI submits structured requisitions. */
export function ingestRequisitions(items: RequisitionIngestItem[]): Promise<ApiResult> {
  return postJson("/api/v1/ld/jobs/ingest", items)
}

/* NOTE: the hardcoded SKILL_GAP_MATRIX / BU_READINESS / SPRINT_THROUGHPUT /
 * ACADEMIC_* / CURRICULUM_GAPS / DEFAULT_ROI datasets were deleted in Round 1.
 * The analytics, academic and ROI views now read live endpoints. Do not
 * reintroduce placeholder datasets here — if an endpoint is missing, add the
 * endpoint. PIPELINE_STEPS below is a static UI legend, not data. */
export const PIPELINE_STEPS: PipelineStep[] = [
  { id: 1, label: "Course Standardizer", icon: "file-check-2", state: "done" },
  { id: 2, label: "Skill Diagnostic", icon: "activity", state: "done" },
  { id: 3, label: "Pathway Generator", icon: "route", state: "active" },
  { id: 4, label: "Job Matchmaker", icon: "target", state: "pending" },
]








export const LEVEL_TO_TIER: Record<number, CompetencyTier> = {
  6: "Expert",
  5: "Expert",
  4: "Intermediate",
  3: "Intermediate",
  2: "Beginner",
  1: "Beginner",
  0: "No Evidence"
}

function getDomainForCompetency(name: string): "Technical" | "Data" | "Business" | "Soft Skills" {
  const cl = (name || "").toLowerCase()
  if (/data|analytic|visuali|statist|research|learning|database|machine learning|intelligence/.test(cl)) {
    return "Data"
  }
  if (/business|governance|budget|audit|compliance|strategy|ethics|needs|stakeholder|financial|product|process/.test(cl)) {
    return "Business"
  }
  if (/management|communication|collaborat|people|agile|leadership|team|problem solving|soft/.test(cl)) {
    return "Soft Skills"
  }
  return "Technical"
}

function parseCompetencies(compInput: any): Competency[] {
  if (!compInput) return []
  const list = Array.isArray(compInput) ? compInput : Object.values(compInput)
  return list.map((c: any) => {
    const rawScore = c.current ?? c.score ?? 2.0
    const curLevel = c.current_level ?? (rawScore >= 3.0 ? 5 : rawScore >= 1.8 ? 3 : rawScore >= 0.5 ? 2 : 0)
    const reqLevel = c.required_level ?? 3
    const compName = c.name || c.skill_name || "Competency"
    const compDomain = (c.domain && ["Technical", "Data", "Business", "Soft Skills"].includes(c.domain))
      ? c.domain
      : getDomainForCompetency(compName)
    return {
      name: compName,
      domain: compDomain,
      targetLevel: LEVEL_TO_TIER[reqLevel] || "Intermediate",
      proficiency: LEVEL_TO_TIER[curLevel] || scoreToTier(rawScore),
      score: rawScore,
      met: c.status === "Met" || Boolean(c.met)
    }
  })
}

function formatWeekTitle(compList: string[], weekNum: number): string {
  if (!compList || compList.length === 0) return `Upskilling Module ${weekNum}`
  if (compList.length === 1) return compList[0]
  return `${compList[0]} & ${compList[1]}`
}

function parseEncodedPathwayStrings(encodedList: string[]): LearningWeek[] {
  return encodedList.map((str, idx) => {
    const compList = str.split("||").map((s) => s.trim()).filter(Boolean)
    const weekNum = idx + 1
    const title = formatWeekTitle(compList, weekNum)
    return {
      week: weekNum,
      title: title,
      status: idx === 0 ? "ACTIVE" : "READY",
      skills: compList.map((name) => ({
        name,
        tier: "Intermediate" as const,
      })),
    }
  })
}

function parsePathway(pathwayInput: any): LearningWeek[] {
  if (!pathwayInput || !Array.isArray(pathwayInput)) return []
  if (pathwayInput.length > 0 && typeof pathwayInput[0] === "string") {
    return parseEncodedPathwayStrings(pathwayInput as string[])
  }
  return pathwayInput.map((w: any, idx: number) => {
    const compList: string[] = w.competencies || (w.competency ? [w.competency] : [])
    const cleanTitle = w.title && !w.title.includes("+") ? w.title : formatWeekTitle(compList, w.week || idx + 1)
    const statusUpper = (w.status ? w.status.toUpperCase() : "READY") as WeekStatus
    const skills = compList.length > 0
      ? compList.map((skillName: string) => ({
          name: typeof skillName === "string" ? skillName : (skillName as any).name || "Skill",
          tier: LEVEL_TO_TIER[w.target_level || 3] || "Intermediate"
        }))
      : [{ name: cleanTitle, tier: "Expert" as const }]

    return {
      week: w.week || idx + 1,
      title: cleanTitle,
      status: statusUpper === "ACTIVE" ? "ACTIVE" : statusUpper === "DONE" ? "DONE" : statusUpper === "LOCKED" ? "LOCKED" : "READY",
      skills: skills
    }
  })
}

/** Legacy dashboard categories / scores are retained for compatibility;
 * legacy aliases are mapped here at the boundary. */
/** 0-4 domain score -> display tier. Standardized PSF Grading Scale. */
export function scoreToTier(score: number): CompetencyTier {
  if (score >= 3.0) return "Expert"
  if (score >= 1.8) return "Intermediate"
  if (score >= 1.0) return "Beginner"
  return "No Evidence"
}

export function normalizeStage(raw: any): PipelineStage {
  const v = String(raw || "").toUpperCase()
  if (v === "DIAGNOSTIC") return "ASSESSING"
  if (v === "READY") return "DEPLOYMENT_READY"
  if (["ASSESSING", "TARGETING", "TRAINING", "DEPLOYMENT_READY", "REDEPLOYED"].includes(v)) {
    return v as PipelineStage
  }
  return "TRAINING"
}

export function formatStage(stage: string): string {
  if (!stage) return "Assessing"
  const s = String(stage).toUpperCase()
  if (s === "DEPLOYMENT_READY" || s === "DEPLOYMENT READY") return "Deployment Ready"
  if (s === "ASSESSING") return "Assessing"
  if (s === "TARGETING") return "Targeting"
  if (s === "TRAINING") return "Training"
  if (s === "REDEPLOYED") return "Redeployed"
  return stage
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

function transformBackendTalent(t: any): Candidate {
  const competencies = parseCompetencies(t.competency_results || t.competencies || t.skill_matrix)
  const pathway = parsePathway(t.pathway || t.learning_pathway || t.pathway_plan)

  const rawReadiness = t.readiness_score ?? t.readiness ?? 50
  const numericReadiness = Math.round(rawReadiness <= 1.0 ? rawReadiness * 100 : rawReadiness)

  // Group competencies by domain to compute exact domain summary tiers
  const domainMap: Record<string, Competency[]> = {
    Technical: [],
    Data: [],
    Business: [],
    "Soft Skills": []
  }

  competencies.forEach((c) => {
    const d = c.domain in domainMap ? c.domain : getDomainForCompetency(c.name)
    domainMap[d].push(c)
  })

  const tierToVal: Record<CompetencyTier, number> = {
    Expert: 3.0,
    Intermediate: 2.0,
    Beginner: 1.0,
    "No Evidence": 0.0
  }

  const cats: Record<string, number> = t.categories || {}

  const getDomainScore = (domain: "Technical" | "Data" | "Business" | "Soft Skills"): number => {
    const comps = domainMap[domain]
    if (comps && comps.length > 0) {
      const sum = comps.reduce((acc, c) => acc + (c.score ?? tierToVal[c.proficiency] ?? 2.0), 0)
      return Math.round((sum / comps.length) * 10) / 10
    }
    const catScore = cats[domain] ?? cats[domain.replace(" Skills", "")]
    if (typeof catScore === "number" && catScore > 0) {
      return Math.round(catScore * 10) / 10
    }
    return 0.0
  }

  const domainScores = {
    Technical: getDomainScore("Technical"),
    Data: getDomainScore("Data"),
    Business: getDomainScore("Business"),
    "Soft Skills": getDomainScore("Soft Skills")
  }

  const domainSummary = {
    Technical: scoreToTier(domainScores.Technical),
    Data: scoreToTier(domainScores.Data),
    Business: scoreToTier(domainScores.Business),
    "Soft Skills": scoreToTier(domainScores["Soft Skills"])
  }

  const verifiedStrengths: string[] = []
  if (t.strengths && Array.isArray(t.strengths) && t.strengths.length > 0) {
    verifiedStrengths.push(...t.strengths)
  } else if (t.verifiedStrengths && Array.isArray(t.verifiedStrengths) && t.verifiedStrengths.length > 0) {
    verifiedStrengths.push(...t.verifiedStrengths)
  } else {
    const metComps = competencies.filter(c => c.met || c.score >= 2.5)
    if (metComps.length > 0) {
      verifiedStrengths.push(...metComps.map(c => `${c.name} — Verified ${c.proficiency}`))
    } else {
      verifiedStrengths.push(`Core Alignment: ${t.target_role || t.role || "Target Role"} Benchmark Qualified`)
      verifiedStrengths.push(`Verified Academic Record: ${t.target_bu || "Corporate Track"} Qualified`)
    }
  }

  const bridgingStrategy: string[] = []
  if (t.critical_gaps && Array.isArray(t.critical_gaps) && t.critical_gaps.length > 0) {
    bridgingStrategy.push(...t.critical_gaps.filter(Boolean))
  } else if (t.bridgingStrategy && Array.isArray(t.bridgingStrategy) && t.bridgingStrategy.length > 0) {
    bridgingStrategy.push(...t.bridgingStrategy.filter(Boolean))
  } else if (t.justification) {
    const lines = String(t.justification).split("\n\n").filter((x: string) => x.trim().length > 0)
    bridgingStrategy.push(...lines)
  } else {
    const unMet = competencies.filter(c => !c.met)
    if (unMet.length > 0) {
      bridgingStrategy.push(`Remediating ${unMet.length} open competency gap${unMet.length > 1 ? "s" : ""} via 4-week micro-learning pathway.`)
      bridgingStrategy.push(`Priority focus: ${unMet.slice(0, 2).map(c => c.name).join(", ")}.`)
    } else {
      bridgingStrategy.push(`All benchmark competencies cleared for ${t.target_role || t.role || "Target Role"}.`)
      bridgingStrategy.push(`Candidate is fully benchmark-cleared for direct deployment to ${t.target_bu || "BPI"}.`)
    }
  }

  return {
    id: t.talent_id || t.id || "T001",
    name: t.name || "Candidate",
    initials: t.initials || (t.name ? t.name.split(" ").map((n: string) => n[0]).join("") : "TC"),
    targetRole: t.target_role || t.role || t.targetRole || "Data Analyst",
    businessUnit: t.target_bu || t.businessUnit || "BPI",
    stage: normalizeStage(t.pipeline_stage || t.status || t.stage),
    readiness: numericReadiness,
    openings: t.openings || 3,
    evaluationStatus: (t.evaluation_status || "Current") as any,
    domainSummary: domainSummary as any,
    domainScores,
    competencies: competencies,
    pathway: pathway,
    verifiedStrengths: verifiedStrengths,
    bridgingStrategy: bridgingStrategy,
    alternativeRoles: (t.alternative_roles || t.alternativeRoles || []).map((r: any) => ({
      role: r.role || r.name,
      fit: r.fit || 70,
      whyNotYet: r.whyNotYet || r.gaps || "Skill gaps undergoing remediation."
    })),
    careerPath: t.career_path || t.careerPath || [
      { label: "Current Placement", detail: `${t.target_role || "Data Analyst"} @ ${t.target_bu || "BPI"}` }
    ],
    savings: t.savings || 150000
  }
}

export async function fetchLiveCandidates(): Promise<Candidate[]> {
  if (typeof window === "undefined") return []
  try {
    const res = await fetch("/api/v1/ld/talents")
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    if (Array.isArray(data)) {
      return data.map((t: any) => transformBackendTalent(t))
    }
  } catch (err) {
    console.warn("FastAPI backend error:", err)
  }
  return []
}

export async function fetchLiveRequisitions(): Promise<Requisition[]> {
  if (typeof window === "undefined") return []
  try {
    const res = await fetch("/api/v1/ld/bus")
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    if (Array.isArray(data)) {
      return data.map((b: any, idx: number) => ({
        id: `REQ-0${idx + 1}`,
        businessUnit: b.bu_name || b.bu || "Business Unit",
        role: b.role || "Role Opening",
        headcount: b.vacancies || b.openings || 0,
        essentialSkills: (b.skills || []).map((s: string) => ({
          name: typeof s === "string" ? s : (s as any).name,
          tier: "Intermediate" as const
        }))
      }))
    }
  } catch (e) {
    console.warn("Failed to fetch live requisitions:", e)
  }
  return []
}

export async function fetchCandidateDetail(talentId: string): Promise<Partial<Candidate> | null> {
  if (typeof window === "undefined") return null
  try {
    const res = await fetch(`/api/v1/ld/diagnostic_view/${talentId}`)
    if (!res.ok) return null
    const d = await res.json()
    return transformBackendTalent({
      talent_id: d.talent_id,
      name: d.name,
      target_role: d.role,
      target_bu: d.target_bu,
      pipeline_stage: d.status,
      readiness_score: d.diagnostic?.readiness_score,
      competencies: d.diagnostic?.skill_matrix,
      categories: d.diagnostic?.categories,
      pathway_plan: d.routing?.pathway,
      strengths: d.matchmaking?.strengths,
      justification: d.matchmaking?.agent_justification,
      critical_gaps: d.matchmaking?.recommended_bridging_strategy ? [d.matchmaking.recommended_bridging_strategy] : [],
      alternative_roles: d.matchmaking?.top_alternative_roles,
      career_path: d.matchmaking?.career_path
    })
  } catch (e) {
    console.warn("Failed to fetch diagnostic detail:", e)
  }
  return null
}

export async function handleExtractCv(cvFile: File | null, transcriptFile: File | null, mode: string = "ai") {
  if (typeof window === "undefined") return null
  try {
    const formData = new FormData()
    if (cvFile) formData.append("cv", cvFile)
    if (transcriptFile) formData.append("transcript", transcriptFile)
    formData.append("mode", mode)

    const res = await fetch("/api/v1/ld/talents/extract_cv", {
      method: "POST",
      body: formData
    })
    if (!res.ok) {
      const err = await res.json()
      throw new Error(err.detail || "Extraction failed")
    }
    return await res.json()
  } catch (e: any) {
    console.warn("CV extraction error:", e)
    throw e
  }
}

export async function handleRegisterCandidate(payload: {
  name: string
  businessUnit: string
  role: string
  academicRecords?: string
  certifications?: string
}): Promise<ApiResult> {
  /* ROUND 0.3 — grade and score are on a 0.0-1.0 scale (1.0 = best), matching
   * AcademicRecord/Certification on the backend and what cv_extractor emits.
   *
   * This function previously sent grade: "1.50" (a string, PH scale) and
   * score: 4.0. Both are out of range. Worse, diagnostic_agent treats a cert
   * score >= 0.999 as the L&D asserted-mastery signal, so EVERY skill typed
   * into this form was credited as an unverified admin bypass at L4.
   * The backend now rejects out-of-range values instead of silently inflating.
   *
   * "0.85" is a deliberate neutral default: solid evidence (-> PSF L2), not
   * assumed mastery. Replace with a real per-item input when the form grows
   * proper grade/score fields.
   */
  const DEFAULT_GRADE = 0.85
  const DEFAULT_SCORE = 0.85

  const parseEntry = (raw: string, fallbackValue: number): [string, number] => {
    // Accepts "Python" or "Python: 0.9" / "Python 0.9".
    const m = raw.match(/^(.*?)[\s:]+([01](?:\.\d+)?)\s*$/)
    if (m) {
      const value = Math.min(1, Math.max(0, parseFloat(m[2])))
      return [m[1].trim(), value]
    }
    return [raw.trim(), fallbackValue]
  }

  const rawAcad = payload.academicRecords ? payload.academicRecords.split(",") : ["BS Computer Science"]
  const academic_records = rawAcad
    .filter((c) => c.trim())
    .map((c) => {
      const [course, grade] = parseEntry(c, DEFAULT_GRADE)
      return { course: course || "BS Computer Science", grade }
    })

  const rawCerts = payload.certifications ? payload.certifications.split(",") : ["Python"]
  const certifications = rawCerts
    .filter((s) => s.trim())
    .map((s) => {
      const [skill, score] = parseEntry(s, DEFAULT_SCORE)
      return { skill: skill || "Python Programming", score }
    })

  return postJson("/api/v1/ld/talents/add", {
    name: payload.name || "New Candidate",
    target_bu: payload.businessUnit || "Telecom BU",
    role: payload.role || "Data Scientist",
    academic_records,
    certifications,
  })
}

export async function handleDeployCandidate(candidateId: string): Promise<ApiResult> {
  return apiRequest(`/api/v1/ld/deploy/${candidateId}`, { method: "POST" })
}

export async function handleMarkWeek(candidateId: string, week: number, status: string): Promise<ApiResult> {
  return postJson(`/api/v1/ld/talents/${candidateId}/mark_week`, { week, status })
}

export async function handleUpskillReassess(
  candidateId: string,
): Promise<{ ok: boolean; readiness?: number; message?: string }> {
  const res = await apiRequest(`/api/v1/ld/talents/${candidateId}/reassess`, { method: "POST" })
  if (!res.ok) return { ok: false, message: res.detail }
  const data = res.data || {}
  const rScore = data.readiness_score ?? data.passport?.readiness_score
  const readiness = rScore !== undefined ? Math.round(rScore <= 1.0 ? rScore * 100 : rScore) : undefined
  return { ok: true, readiness }
}

/* ROUND 0.1 — the pathway override had FOUR stacked contract bugs, any one of
 * which was enough to make it do nothing:
 *
 *   1. sent `module_name`; OverridePathwayRequest requires `module_id`  -> 422
 *   2. sent the module TITLE; the backend matches on the week number
 *   3. sent UI labels ("Bypass Module & Mark Mastered"); the backend
 *      compares against the literals "BYPASS" and "ADD"
 *   4. the 422 was swallowed and reported as success (see apiRequest above)
 *
 * The backend endpoint itself is correct: with the right payload, bypassing
 * all four modules moves readiness to 1.00 and status to DEPLOYMENT_READY.
 */
export type OverrideAction = "BYPASS" | "ADD"

/** Maps the dropdown label to the literal the backend compares against. */
export function toOverrideAction(label: string): OverrideAction {
  return /reset|not yet|re-?activate|withdraw/i.test(label) ? "ADD" : "BYPASS"
}

export async function handleBypassOverride(payload: {
  candidateId: string
  /** Week number of the module being overridden. */
  week: number
  action: OverrideAction
  notes: string
}): Promise<ApiResult> {
  return postJson(`/api/v1/ld/talents/${payload.candidateId}/override_pathway`, {
    // The backend strips the word "week" and compares the remainder to the
    // week number, so "Week 3" is the unambiguous form.
    module_id: `Week ${payload.week}`,
    action: payload.action,
    notes: payload.notes || null,
  })
}

export async function handleRunMatchmaking(): Promise<ApiResult> {
  // NOTE: this endpoint returns a Server-Sent Events stream, not JSON, so
  // apiRequest's body parse yields null. A 2xx still means it ran.
  return apiRequest("/api/v1/ld/matchmake", { method: "POST" })
}
