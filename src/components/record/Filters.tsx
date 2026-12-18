import { Input } from '@/components/ui/8bit/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/8bit/select'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/8bit/toggle-group'
import { Button } from '@/components/ui/8bit/button'
import { MODEL_SHORT, MODELS, type Entities } from '@/lib/data'
import { DEFAULTS, type Filters, type ResultFilter, type StatFilter } from '@/lib/record'
import type { Mode } from '@/lib/grading'

const lab = 'mb-1 block text-xs text-dim'

interface Props { f: Filters; set: (f: Filters) => void; entities: Entities | null; intervalLevel: number; pctText: string }

export default function FilterBar({ f, set, entities, intervalLevel, pctText }: Props) {
  const teams = Object.entries(entities?.teams ?? {}).filter(([, t]) => t.abbr).sort((a, b) => a[1].abbr.localeCompare(b[1].abbr))
  return (
    <form className="grid gap-3 border-2 border-border bg-card p-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Filters" onSubmit={(e) => e.preventDefault()}>
      <div>
        <span id="f-origin" className={lab}>Record</span>
        <ToggleGroup type="single" aria-labelledby="f-origin" value={f.origin} onValueChange={(v) => v && set({ ...f, origin: v as Filters['origin'] })} className="flex-wrap gap-2" font="normal" variant="outline">
          <ToggleGroupItem value="live" font="normal" className="px-2">Live</ToggleGroupItem>
          <ToggleGroupItem value="backfilled" font="normal" className="px-2">Backfilled</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div>
        <span id="f-tol" className={lab}>Tolerance mode</span>
        <ToggleGroup type="single" aria-labelledby="f-tol" value={f.tol} onValueChange={(v) => v && set({ ...f, tol: v as Mode })} className="flex-wrap gap-2" font="normal" variant="outline">
          <ToggleGroupItem value="interval" font="normal" className="px-2">Interval</ToggleGroupItem>
          <ToggleGroupItem value="percent" font="normal" className="px-2">Percent</ToggleGroupItem>
        </ToggleGroup>
        <p className="mt-1 text-xs text-dim">{f.tol === 'interval' ? `Win if the actual is inside the model's ${Math.round(intervalLevel * 100)}% interval.` : pctText}</p>
      </div>
      <div className="sm:col-span-2">
        <span id="f-model" className={lab}>Models</span>
        <ToggleGroup type="multiple" aria-labelledby="f-model" value={f.models} onValueChange={(v) => set({ ...f, models: v.length ? v : [...MODELS] })} className="flex-wrap gap-2" font="normal" variant="outline">
          {MODELS.map((m) => <ToggleGroupItem key={m} value={m} font="normal" className="px-2">{MODEL_SHORT[m]}</ToggleGroupItem>)}
        </ToggleGroup>
      </div>
      <div>
        <label htmlFor="f-stat" className={lab}>Stat</label>
        <Select value={f.stat} onValueChange={(v) => set({ ...f, stat: v as StatFilter })}>
          <SelectTrigger id="f-stat" font="normal"><SelectValue /></SelectTrigger>
          <SelectContent font="normal">
            <SelectItem value="all">All stats</SelectItem><SelectItem value="win">Game picks</SelectItem><SelectItem value="pts">Points</SelectItem>
            <SelectItem value="reb">Rebounds</SelectItem><SelectItem value="ast">Assists</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div>
        <label htmlFor="f-team" className={lab}>Team (games: either side)</label>
        <Select value={f.team} onValueChange={(v) => set({ ...f, team: v })}>
          <SelectTrigger id="f-team" font="normal"><SelectValue /></SelectTrigger>
          <SelectContent font="normal">
            <SelectItem value="all">All teams</SelectItem>
            {teams.map(([id, t]) => <SelectItem key={id} value={id}>{t.abbr}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      <div>
        <label htmlFor="f-from" className={lab}>From</label>
        <Input id="f-from" type="date" font="normal" value={f.from} onChange={(e) => set({ ...f, from: e.target.value })} />
      </div>
      <div>
        <label htmlFor="f-to" className={lab}>To</label>
        <Input id="f-to" type="date" font="normal" value={f.to} onChange={(e) => set({ ...f, to: e.target.value })} />
      </div>
      <div>
        <label htmlFor="f-result" className={lab}>Result list shows</label>
        <Select value={f.result} onValueChange={(v) => set({ ...f, result: v as ResultFilter })}>
          <SelectTrigger id="f-result" font="normal"><SelectValue /></SelectTrigger>
          <SelectContent font="normal">
            <SelectItem value="all">All results</SelectItem><SelectItem value="win">Wins</SelectItem><SelectItem value="loss">Losses</SelectItem><SelectItem value="dnp">DNP (voided)</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div className="flex items-end">
        <Button type="button" size="sm" font="normal" variant="outline" onClick={() => set({ ...DEFAULTS })}>Reset filters</Button>
      </div>
    </form>
  )
}
