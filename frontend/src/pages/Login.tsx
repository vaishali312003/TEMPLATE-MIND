import { type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import * as api from '../api'
import { useAction } from '../hooks'
import { card, ErrorText } from '../shared'

export function Login() {
  const go = useNavigate()
  const { busy, error, run } = useAction()
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    run(async () => {
      api.setToken(await api.login(String(f.get('email')), String(f.get('password'))))
      go('/templates')
    })
  }
  return (
    <main className="grid min-h-screen md:grid-cols-2">
      <div className="brand flex flex-col justify-center gap-4 p-10 text-white md:p-16">
        <p className="font-serif text-5xl font-bold">Template Mind</p>
        <p className="max-w-sm text-lg text-slate-300">Upload any report format, add your files, and review a ready-to-export draft.</p>
        <span className="h-2 w-24 rounded-full bg-sun" />
      </div>
      <div className="mx-auto w-full max-w-md self-center p-6">
      <h1>Welcome back</h1>
      <form onSubmit={submit} className={card}>
        <label className="block">Email<input name="email" type="email" autoComplete="username" required /></label>
        <label className="block">Password<input name="password" type="password" autoComplete="current-password" required /></label>
        <ErrorText text={error} />
        <button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      </div>
    </main>
  )
}
