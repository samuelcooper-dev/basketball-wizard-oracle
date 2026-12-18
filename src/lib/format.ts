export const pct = (p: number) => `${Math.round(p * 100)}%`

export function localTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return 'time unknown'
  return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', timeZoneName: 'short' })
}
export function clock(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
}
export function dayLabel(date: string): { dow: string; md: string } {
  const d = new Date(`${date}T12:00:00`)
  return { dow: d.toLocaleDateString([], { weekday: 'short' }), md: d.toLocaleDateString([], { month: 'short', day: 'numeric' }) }
}
export function ago(iso?: string): string {
  if (!iso) return 'unknown'
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (Number.isNaN(mins)) return 'unknown'
  if (mins < 60) return `${Math.max(mins, 0)} min ago`
  if (mins < 2880) return `${Math.round(mins / 60)} h ago`
  return `${Math.round(mins / 1440)} days ago`
}
const f1 = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1))
export const num = f1
