import { gameTime } from './winprob'

export interface Play {
  n: number; p: number; c: string; tm: number; ty: string; tx: string; hs: number; as: number
  sc: boolean; sv: number; w: string; x: number | null; y: number | null; sh: boolean; pa: number; a: number[]
}
export interface Rated extends Play { score: number; tags: string[]; level: 'normal' | 'notable' | 'big'; margin: number }

/**
 * Simple rule based ratings. Not a model, just points for things a fan would shout about.
 *   made dunk +2, made three +1, and-one +2, steal +2, block +2, clutch basket +2, lead change +1, tie +1
 * Big at 4 or more, notable at 2 or 3. The rules are listed on the page so nobody mistakes them for a trained score.
 */
export const RATING_RULES = 'Dunk +2, three +1, and-one +2, steal +2, block +2, clutch basket +2 (4th quarter or later, under 5 minutes, within 5 points), lead change +1, tie +1. Big is 4 or more.'

export function ratePlays(plays: Play[]): Rated[] {
  const out: Rated[] = []
  let prevMargin = 0
  for (let i = 0; i < plays.length; i++) {
    const p = plays[i]
    const margin = p.hs - p.as
    const tags: string[] = []
    let score = 0
    const t = p.tx.toLowerCase()
    if (p.sc && p.sv >= 2) {
      if (/dunk/.test(t)) { score += 2; tags.push('Dunk') }
      if (p.sv === 3) { score += 1; tags.push('Three') }
      const nxt = plays[i + 1]
      if (nxt && nxt.p === p.p && /free throw - 1 of 1/i.test(nxt.ty) && nxt.a[0] !== undefined && nxt.a[0] === p.a[0]) { score += 2; tags.push('And-one') }
      const g = gameTime(p.p, p.c)
      if (p.p >= 4 && (g.ot || g.left <= 5) && Math.abs(margin) <= 5) { score += 2; tags.push('Clutch') }
    }
    if (/\bsteals\b/.test(t)) { score += 2; tags.push('Steal') }
    if (/\bblocks\b/.test(t)) { score += 2; tags.push('Block') }
    if (p.sc) {
      if (prevMargin !== 0 && margin !== 0 && Math.sign(prevMargin) !== Math.sign(margin)) { score += 1; tags.push('Lead change') }
      else if (margin === 0 && prevMargin !== 0) { score += 1; tags.push('Tie') }
    }
    prevMargin = margin
    out.push({ ...p, score, tags, level: score >= 4 ? 'big' : score >= 2 ? 'notable' : 'normal', margin })
  }
  return out
}

export const periodLabel = (p: number) => (p <= 4 ? `Q${p}` : p === 5 ? 'OT' : `${p - 4}OT`)
