import { Button } from '@/components/ui/8bit/button'
import { navigate } from '@/lib/router'

/** Record and Versus are two views of the same ledger. */
export default function PageNav({ current }: { current: 'record' | 'versus' }) {
  return (
    <nav aria-label="Oracle's Record sections" className="flex flex-wrap gap-2">
      <Button type="button" size="sm" font="normal" variant={current === 'record' ? 'default' : 'outline'} aria-current={current === 'record' ? 'page' : undefined} onClick={() => navigate('/record')}>
        The Record
      </Button>
      <Button type="button" size="sm" font="normal" variant={current === 'versus' ? 'default' : 'outline'} aria-current={current === 'versus' ? 'page' : undefined} onClick={() => navigate('/versus')}>
        Versus over time
      </Button>
    </nav>
  )
}
