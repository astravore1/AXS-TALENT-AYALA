export type CompetencyTier = "Expert" | "Intermediate" | "Beginner" | "No Evidence"

export type PipelineStage = "DIAGNOSTIC" | "TRAINING" | "READY" | "REDEPLOYED"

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
