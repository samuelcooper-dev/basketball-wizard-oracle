import { getLimitations } from '@/lib/data'
import { useAsync } from '@/hooks/useAsync'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/8bit/alert'

const README = 'https://github.com/samuelcooper-dev/basketball-wizard-oracle#known-limitations'

export default function Footer() {
  const lim = useAsync(getLimitations, [])
  return (
    <footer className="mt-8 border-t-2 border-border bg-card px-3 py-6">
      <div className="mx-auto max-w-6xl space-y-4 text-sm">
        <section aria-labelledby="lim-h">
          <h2 id="lim-h" className="mb-2 font-heading text-xs text-gold">Known limitations</h2>
          {lim.status === 'loading' && <p className="text-dim">Loading limitations…</p>}
          {lim.status === 'error' && (
            <Alert variant="destructive"><AlertTitle>Could not load limitations</AlertTitle><AlertDescription>Read them in the README instead.</AlertDescription></Alert>
          )}
          {lim.status === 'ok' && (
            <ul className="grid gap-2 sm:grid-cols-2">
              {lim.data.items.slice(0, 4).map((i) => (
                <li key={i.id}><span className="font-semibold">{i.title}.</span> <span className="text-dim">{i.text}</span></li>
              ))}
            </ul>
          )}
          <p className="mt-2"><a className="text-cyan underline focus-visible:outline-2 focus-visible:outline-ring" href={README} target="_blank" rel="noreferrer">All known limitations in the README</a></p>
        </section>
        <p className="text-dim">
          Data: ESPN public site API (unofficial). Player headshots hotlinked from ESPN. Injury history: NBA official report as compiled by SportsDataverse.
          Non-commercial, free to use. Predictions are model output, not advice.
        </p>
      </div>
    </footer>
  )
}
