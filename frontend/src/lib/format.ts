import type { RepResult, Verdict } from '../types'

/** Every verdict is shown as icon + word + colour, never colour alone. */
export const VERDICT: Record<
  Verdict,
  { word: string; short: string; icon: string; text: string; bg: string; ring: string }
> = {
  meets_standard: {
    word: 'Meets the standard',
    short: 'Meets',
    icon: '✓',
    text: 'text-good-ink',
    bg: 'bg-good',
    ring: 'ring-good/50',
  },
  does_not_meet_standard: {
    word: 'Does not meet the standard',
    short: 'Needs work',
    icon: '✕',
    text: 'text-bad-ink',
    bg: 'bg-bad',
    ring: 'ring-bad/60',
  },
  cannot_assess: {
    word: 'Cannot assess',
    short: "Can't tell",
    icon: '?',
    text: 'text-ink-2',
    bg: 'bg-unsure',
    ring: 'ring-unsure/50',
  },
}

export const REASON: Record<string, string> = {
  borderline: 'Too close to call',
  low_visibility: 'Not clearly visible',
  bar_not_tracked: 'Bar not tracked',
  not_side_view: 'Not a side view',
  rep_incomplete: 'Rep cut off',
  not_visible_from_side: "Can't be seen from the side",
  not_in_video_scope: 'Not shown in a squat video',
  no_rep_assessed: 'No rep assessed',
}

export const FRAME_REASON: Record<string, string> = {
  no_person: 'No lifter',
  body_out_of_frame: 'Body out of frame',
  not_side_view: 'Not side-on',
  low_confidence: 'Unclear',
  multiple_people: 'Several people',
  camera_cut: 'Camera cut',
  not_upright: 'Not upright',
  hip_or_knee_hidden: 'Hip/knee hidden',
}

export function repName(r: Pick<RepResult, 'rep' | 'partial_id'>): string {
  return r.rep ? `Rep ${r.rep}` : `Partial ${r.partial_id}`
}

export function repKey(r: Pick<RepResult, 'rep' | 'partial_id'>): string {
  return String(r.rep ?? r.partial_id)
}

export function clock(s: number): string {
  if (!Number.isFinite(s)) return '–'
  const m = Math.floor(s / 60)
  const sec = s - m * 60
  return `${m}:${sec.toFixed(1).padStart(4, '0')}`
}

export function duration(s: number): string {
  if (s < 60) return `${Math.max(1, Math.round(s))} s`
  const m = Math.floor(s / 60)
  const rest = Math.round(s - m * 60)
  return rest ? `${m} min ${rest} s` : `${m} min`
}

export function pages(p: number[]): string {
  return (p.length > 1 ? 'ref pp. ' : 'ref p. ') + p.join(', ')
}

export function humanLabel(label: string | null): string {
  return label ? label.replaceAll('_', ' ') : ''
}
