// Where the live Worker lives. Empty means "not deployed yet": the Arena then shows its offline state and makes no request.
// Set at build time with VITE_LIVE_API, or edit the fallback after the Worker's first deploy.
export const LIVE_API_URL: string = (import.meta.env.VITE_LIVE_API as string | undefined) ?? ''
