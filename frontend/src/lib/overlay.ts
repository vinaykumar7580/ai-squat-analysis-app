import type { OverlayFrame } from '../types'

/** Index of the analysed frame shown at time t, or -1 if none is close. */
export function frameAt(frames: OverlayFrame[], t: number, fps: number): number {
  let lo = 0
  let hi = frames.length - 1
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (frames[mid].t <= t + 0.5 / fps) lo = mid
    else hi = mid - 1
  }
  return frames.length && Math.abs(frames[lo].t - t) <= 1.5 / fps ? lo : -1
}
