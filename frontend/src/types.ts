// Shapes returned by the API (backend/app/jobs.py, pipeline/assess.py, pipeline/feedback.py).

export type Verdict = 'meets_standard' | 'does_not_meet_standard' | 'cannot_assess'

export interface Health {
  ok: boolean
  ai_feedback: boolean
  model: string | null
  limits: { max_upload_mb: number; max_duration_s: number }
}

export interface ApiErrorBody {
  code: string
  message: string
}

export interface JobStatus {
  job_id: string
  state: 'queued' | 'running' | 'done' | 'error'
  stage: string | null
  stage_label: string
  progress: number
  eta_s?: number
  queue_position: number | null
  error: ApiErrorBody | null
  original_filename: string
}

export interface Range {
  min: number | null
  max: number | null
}

export interface Measurement {
  metric: string
  value: number
  uncertainty: number
  interval: [number, number]
  unit: string
  unit_definition: string
  text: string
  method: string | null
  inputs: Record<string, string | number> | null
  uncertainty_note: string
}

export interface RuleVerdict {
  rule_id: string
  name: string
  category: string
  side_view: 'assessable' | 'partial'
  standard: string
  phase: string
  timestamp_s: number
  time_range_s: [number, number] | null
  ref_pages: number[]
  verdict: Verdict
  label: string | null
  leaning: string | null
  reason: string | null
  reason_text: string | null
  measurement: Measurement | null
  bands?: {
    meets: string
    fails: Record<string, string>
    origin: string
    meets_range?: Range
    fail_ranges?: (Range & { label: string })[]
  }
  feedback: string | null
  caveats: string[]
}

export interface RepResult {
  rep: number | null
  partial_id: string | null
  complete: boolean
  start_t: number
  bottom_t: number
  end_t: number
  bottom_in_view: boolean
  bar_found: boolean | null
  view: { side_view_ratio: number; est_camera_angle_deg: number } | null
  notes: string[]
  verdicts: RuleVerdict[]
  counts: Record<Verdict, number>
}

export interface RuleSummary {
  rule_id: string
  name: string
  side_view: string
  overall: Verdict | 'meets_where_assessed'
  meets: number
  does_not_meet: number
  cannot_assess: number
  cannot_assess_reasons: Record<string, number>
  failed_reps: string[]
  fail_labels: string[]
  ref_pages: number[]
}

export interface NotAssessable {
  rule_id: string
  name: string
  verdict: 'cannot_assess'
  reason: string
  reason_text: string
  why: string
  self_check: string | null
  ref_pages: number[]
}

export interface Assessment {
  summary: {
    headline: string
    video_issues: string[]
    complete_reps: number
    partial_movements_assessed: number
    partial_movements_not_assessed: number
    rejected_movements: number
    usable_share: number
  }
  verdict_rule: string
  rules: RuleSummary[]
  reps: RepResult[]
  not_assessable: NotAssessable[]
}

export interface FeedbackFinding {
  rep: number | string
  rule_id: string
  result: Verdict
  explanation: string
  feedback: string | null
  uncertainty: string | null
}

export interface Feedback {
  source: 'ai' | 'rules'
  model: string | null
  fallback_reason: string | null
  overall_summary: string
  top_priority: { rule_id: string; why: string } | null
  findings: FeedbackFinding[]
  not_checked: { rule_id: string; why: string; self_check: string | null }[]
}

/** One analysed frame: points are [x, y, observed(1)/estimated(0)]; bar is [x, y, r, observed]. */
export interface OverlayFrame {
  t: number
  ok: boolean
  why: string | null
  side: 'left' | 'right' | null
  lm: Record<string, [number, number, number]> | null
  bar: [number, number, number, number] | null
}

export interface AnalysisResult {
  job_id: string
  video: { url: string; width: number; height: number; fps: number; duration_s: number }
  summary: Assessment['summary']
  assessment: Assessment
  feedback: Feedback
  overlay: { analysed_fps: number; points: string[]; frames: OverlayFrame[] }
}
