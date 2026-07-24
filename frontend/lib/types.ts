export type CompetencyTier = "Expert" | "Intermediate" | "Beginner" | "No Evidence"

/* Mirrors the backend's TalentRoster.status vocabulary exactly. The previous
 * set ("DIAGNOSTIC" | "READY") did not match anything the API emits, so stage
 * comparisons in pipeline-view.tsx were unreachable and candidates were sorted
 * into the wrong columns. Use normalizeStage() in lib/data.ts to coerce. */
export type PipelineStage =
  | "ASSESSING"
  | "TARGETING"
  | "TRAINING"
  | "DEPLOYMENT_READY"
  | "REDEPLOYED"

export type WeekStatus = "DONE" | "ACTIVE" | "READY" | "LOCKED"

export interface SkillBadge {
  name: string
  tier: CompetencyTier
}

export interface Competency {
  name: string
  domain: "Technical" | "Data" | "Business" | "Soft Skills"
  targetLevel: CompetencyTier
  proficiency: CompetencyTier
  score: number
  met: boolean
}

export interface LearningWeek {
  week: number
  title: string
  status: WeekStatus
  skills: SkillBadge[]
}

export interface AlternativeRole {
  role: string
  fit: number
  whyNotYet: string
}

export interface CareerStage {
  label: string
  detail: string
}

export interface Candidate {
  id: string
  name: string
  initials: string
  targetRole: string
  businessUnit: string
  stage: PipelineStage
  readiness: number
  openings: number
  evaluationStatus: "Current" | "Outdated - Needs Re-run"
  domainSummary: Record<Competency["domain"], CompetencyTier>
  /** Raw 0-4 per-domain scores from the backend's `categories` block. */
  domainScores?: Record<string, number>
  competencies: Competency[]
  pathway: LearningWeek[]
  verifiedStrengths: string[]
  bridgingStrategy: string[]
  alternativeRoles: AlternativeRole[]
  careerPath: CareerStage[]
  savings: number
}

export interface Requisition {
  id: string
  businessUnit: string
  role: string
  headcount: number
  essentialSkills: SkillBadge[]
}

export interface ROIMetrics {
  costPerRedeployment: number
  hoursPerModule: number
  hourlyRate: number
  platformCost: number
}

export interface KpiCard {
  label: string
  value: string
  icon: string
  accent: string
}

export interface PipelineStep {
  id: number
  label: string
  icon: string
  state: "done" | "active" | "pending"
}

export interface AcademicCourse {
  degree: string
  units: Record<string, number>
}

export interface CurriculumGap {
  course: string
  alignment: number
  note: string
}
