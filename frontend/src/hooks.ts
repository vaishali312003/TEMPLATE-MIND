import { useEffect, useState } from 'react'

export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run }
}

export function useLoad<T extends object>(load: () => Promise<T>, key: string) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  useEffect(() => {
    let timer: number
    let live = true
    const tick = () =>
      load().then((d) => {
        if (!live) return
        setData(d)
        const s = 'status' in d ? d.status : ''
        if (s === 'pending' || s === 'processing' || s === 'generating') timer = window.setTimeout(tick, 2000)
      }).catch((e: Error) => live && setError(e.message))
    tick()
    return () => { live = false; clearTimeout(timer) }
  }, [key])
  return { data, setData, error }
}
