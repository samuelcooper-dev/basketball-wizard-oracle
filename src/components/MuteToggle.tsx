import { Volume2, VolumeX } from 'lucide-react'
import { Toggle } from '@/components/ui/8bit/toggle'
import { setMuted } from '@/lib/audio'

export function MuteToggle({ muted }: { muted: boolean }) {
  return (
    <Toggle pressed={muted} onPressedChange={(p: boolean) => setMuted(p)} aria-label={muted ? 'Unmute music' : 'Mute music'}>
      {muted ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
    </Toggle>
  )
}
