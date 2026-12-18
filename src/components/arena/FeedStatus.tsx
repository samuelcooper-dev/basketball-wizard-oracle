import { Alert, AlertDescription, AlertTitle } from '@/components/ui/8bit/alert'
import { Button } from '@/components/ui/8bit/button'
import { ageSeconds, liveConfigured, useNow, type Feed } from '@/lib/live'

export const STALE_AFTER_S = 60

export function isStale(f: Feed<unknown>, now: number, live: boolean): boolean {
  if (f.stale || f.failures > 0) return true
  return live && f.data !== null && ageSeconds(f, now) > STALE_AFTER_S
}

/** Shown when a poll fails or the Worker is serving an old copy. The last good data stays on the page. */
const REASONS: Record<string, string> = {
  backoff: 'The relay is pausing because the upstream feed pushed back',
  'upstream-unavailable': 'The upstream feed did not answer',
}
const why = (r: string) => REASONS[r] ?? r

export function StaleBanner({ feed, live, what }: { feed: Feed<unknown>; live: boolean; what: string }) {
  const now = useNow()
  if (!liveConfigured()) {
    return (
      <Alert variant="destructive" role="status">
        <AlertTitle className="font-sans">The live feed is not connected</AlertTitle>
        <AlertDescription className="font-sans">The live Worker has not been deployed for this site yet, so there are no live scores. Tonight and the prophecies still work.</AlertDescription>
      </Alert>
    )
  }
  if (!isStale(feed, now, live)) return null
  const age = feed.data ? ageSeconds(feed, now) : null
  return (
    <Alert variant="destructive" role="status">
      <AlertTitle className="font-sans">Stale: the {what} feed is not updating</AlertTitle>
      <AlertDescription className="font-sans">
        {feed.reason ? `${why(feed.reason)}. ` : ''}
        {age !== null ? `Showing the last good data, ${age} s old.` : 'There is no data to show yet.'}
        {feed.failures > 0 ? ` Retrying slowly (attempt ${feed.failures + 1}).` : ''}
      </AlertDescription>
    </Alert>
  )
}

export function UpdatedAgo({ feed, polling }: { feed: Feed<unknown>; polling: boolean }) {
  const now = useNow()
  if (!feed.data) return <span className="text-xs text-dim">{feed.loading ? 'Loading' : 'No data'}</span>
  return (
    <span className="text-xs text-dim" aria-live="off">
      Updated {ageSeconds(feed, now)} s ago{polling ? '' : ', polling is off (game not live)'}
    </span>
  )
}

export function RefreshButton({ onClick }: { onClick: () => void }) {
  return <Button type="button" variant="outline" size="sm" font="normal" className="font-sans!" onClick={onClick}>Refresh</Button>
}
