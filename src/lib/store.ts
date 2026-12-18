// localStorage and sessionStorage can throw (private mode, blocked). Everything goes through here.
export function readStore(kind: 'local' | 'session', key: string): string | null {
  try { return (kind === 'local' ? localStorage : sessionStorage).getItem(key) } catch { return null }
}
export function writeStore(kind: 'local' | 'session', key: string, value: string): void {
  try { (kind === 'local' ? localStorage : sessionStorage).setItem(key, value) } catch { /* ignore */ }
}
