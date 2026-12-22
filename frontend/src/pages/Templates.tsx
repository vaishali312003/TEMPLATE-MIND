import { type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import * as api from '../api'
import { useAction, useLoad } from '../hooks'
import { card, ErrorText, checkFileSizes } from '../shared'

export function Templates() {
  const go = useNavigate()
  const { data, error: loadError } = useLoad(api.listTemplates, 'templates')
  const { busy, error, run } = useAction()
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    run(async () => {
      checkFileSizes(form)
      go(`/templates/${(await api.uploadTemplate(form)).id}`)
    })
  }
  return (
    <>
      <h1>Report templates</h1>
      <form onSubmit={submit} className={card}>
        <label className="block">New template (Word, PDF, photo or text)<input name="file" type="file" accept=".docx,.pdf,.png,.jpg,.jpeg,.txt,.md" required /></label>
        <ErrorText text={error || loadError} />
        <button disabled={busy}>{busy ? 'Uploading…' : 'Upload and analyse'}</button>
      </form>
      <ul className={card}>
        {data?.map((t) => (
          <li key={t.id} className="flex items-center justify-between gap-4 rounded-xl border border-slate-200 p-4 hover:border-accent">
            <Link className="text-accent underline" to={`/templates/${t.id}`}>{t.title}</Link>
            <span className="rounded-full bg-emerald-100 px-3 py-1 text-sm capitalize text-stamp">{t.status}</span>
          </li>
        ))}
      </ul>
    </>
  )
}
