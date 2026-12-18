// Checks the TypeScript live libraries against the Python reference. Run: pnpm dlx tsx scripts/check_live_lib.ts
import { readFileSync } from 'node:fs'
import { winProb, normInv, normCdf } from '../src/lib/winprob'
import { ratePlays, type Play } from '../src/lib/plays'
import { project } from '../src/lib/projection'

let bad = 0
const ok = (c: boolean, m: string) => { if (!c) { bad++; console.log('FAIL', m) } }
const ev = JSON.parse(readFileSync('public/data/live_eval.json', 'utf8'))
for (const g of ev.golden) {
  const p = winProb(g.margin, g.minutes_left, g.p_pre, ev.sigma_per_sqrt_min)
  ok(Math.abs(p - g.p) < 2e-6, `winProb ${JSON.stringify(g)} got ${p}`)
}
ok(Math.abs(normCdf(normInv(0.123)) - 0.123) < 1e-9, 'probit roundtrip')
const mk = (o: Partial<Play>): Play => ({ n: 0, p: 1, c: '10:00', tm: 1, ty: 'Jump Shot', tx: '', hs: 0, as: 0, sc: false, sv: 0, w: '', x: null, y: null, sh: false, pa: 0, a: [], ...o })
const r = ratePlays([
  mk({ n: 1, tx: 'A makes 2-foot driving dunk', sc: true, sv: 2, hs: 2, a: [7] }),
  mk({ n: 2, p: 4, c: '1:00', tx: 'B makes 26-foot three point jumper', sc: true, sv: 3, hs: 2, as: 3, a: [8] }),
  mk({ n: 3, tx: 'C steals', a: [9] }),
])
ok(r[0].tags.includes('Dunk') && r[0].level === 'notable', 'dunk rated')
ok(r[1].tags.includes('Three') && r[1].tags.includes('Clutch') && r[1].tags.includes('Lead change') && r[1].level === 'big', 'clutch lead-changing three is big')
ok(r[2].tags.includes('Steal'), 'steal')
const p0 = project({ pred: 24, lo: 18, hi: 31, predMin: 32, sofar: 0, minPlayed: 0, gameMinLeft: 48 })
ok(Math.abs(p0.pace - 24) < 1e-9, 'start of game pace equals the pre-game prediction')
const p1 = project({ pred: 24, lo: 18, hi: 31, predMin: 32, sofar: 20, minPlayed: 16, gameMinLeft: 24 })
ok(p1.pace > 24 && p1.pace < 40, `hot start pace between prior and naive, got ${p1.pace}`)
ok(project({ pred: 24, lo: 18, hi: 31, predMin: 32, sofar: 30, minPlayed: 34, gameMinLeft: 0 }).pace === 30, 'no time left, pace is what they have')
console.log(bad ? `${bad} failures` : 'all live lib checks pass')
process.exit(bad ? 1 : 0)
