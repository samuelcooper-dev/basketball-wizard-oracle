import { readStore, writeStore } from './store'

const MUTE_KEY = 'bwo.muted'
let el: HTMLAudioElement | null = null
let muted = readStore('local', MUTE_KEY) === '1'
const subs = new Set<() => void>()

export const isMuted = () => muted
export const subscribeAudio = (f: () => void) => { subs.add(f); return () => { subs.delete(f) } }

/** Called from the ENTER click only. A missing or blocked file never throws to the caller. */
export async function startMusic(): Promise<void> {
  try {
    el = new Audio('/audio/theme.mp3')
    el.loop = true
    el.volume = 0.5
    el.muted = muted
    await el.play()
  } catch {
    el = null
  }
}

export function setMuted(m: boolean): void {
  muted = m
  writeStore('local', MUTE_KEY, m ? '1' : '0')
  if (el) el.muted = m
  subs.forEach((f) => f())
}
