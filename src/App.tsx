import { Button } from '@/components/ui/8bit/button'

export default function App() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 p-6 text-center">
      <img src="/brand/wizard.png" alt="Basketball Wizard dunking" className="w-40 max-w-full" />
      <h1 className="text-2xl">Basketball Wizard: The Oracle</h1>
      <p className="text-muted-foreground">The Oracle is waking. Prophecies arrive soon.</p>
      <Button type="button">Enter</Button>
    </main>
  )
}
