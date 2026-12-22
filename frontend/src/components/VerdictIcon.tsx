import {
  ArrowDownToLine,
  Check,
  Crosshair,
  Footprints,
  QuestionMark,
  MoveVertical,
  Ruler,
  Timer,
  TrendingUp,
  X,
  type LucideIcon,
} from 'lucide-react'
import type { Verdict } from '../types'

const VERDICT_ICON: Record<Verdict, LucideIcon> = {
  meets_standard: Check,
  does_not_meet_standard: X,
  cannot_assess: QuestionMark,
}

const RULE_ICON: Record<string, LucideIcon> = {
  depth_below_parallel: ArrowDownToLine,
  bar_over_midfoot: Crosshair,
  bar_path_vertical: MoveVertical,
  back_angle_bottom: Ruler,
  knee_forward_of_toes: Footprints,
  hip_drive: TrendingUp,
  heels_down: Footprints,
  no_pause_at_bottom: Timer,
}

export function VerdictIcon({ verdict, className = 'h-3 w-3' }: { verdict: Verdict; className?: string }) {
  const Icon = VERDICT_ICON[verdict]
  return <Icon className={className} strokeWidth={3} aria-hidden />
}

export function RuleIcon({ rule, className = 'h-4 w-4' }: { rule: string; className?: string }) {
  const Icon = RULE_ICON[rule] ?? Ruler
  return <Icon className={className} aria-hidden />
}
