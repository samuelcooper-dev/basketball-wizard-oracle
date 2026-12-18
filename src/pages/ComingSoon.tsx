import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/8bit/empty'
import { Button } from '@/components/ui/8bit/button'
import { navigate } from '@/lib/router'

const BLURB: Record<string, string> = {
  'The Arena': 'Live games with live predictions. Arrives in Phase 3.',
  Heroes: 'Player character sheets. Arrives in Phase 5.',
  "Oracle's Record": 'The public ledger of when the Oracle was right and wrong. Arrives in Phase 4.',
  Trials: 'Award races. A stretch goal.',
  Duel: 'Friends against the model. Arrives in Phase 6.',
}

export default function ComingSoon({ title }: { title: string }) {
  return (
    <Empty className="mt-8">
      <EmptyHeader>
        <EmptyTitle>{title}: coming soon</EmptyTitle>
        <EmptyDescription>{BLURB[title] ?? 'Not built yet.'}</EmptyDescription>
      </EmptyHeader>
      <Button type="button" onClick={() => navigate('/')}>Back to Tonight</Button>
    </Empty>
  )
}
