import { Link, useParams } from 'react-router-dom'
import * as api from '../api'
import { useLoad } from '../hooks'
import { card, ErrorText } from '../shared'

export function TemplateDetail() {
  const { id = '' } = useParams()
  const { data: t, error } = useLoad(() => api.getTemplate(id), id)
  if (!t) return error ? <ErrorText text={error} /> : <p>Loading template…</p>
  return (
    <>
      <h1>{t.title}</h1>
      {t.status === 'failed' ? <ErrorText text="Analysis failed. Upload the template again." />
        : t.status !== 'completed' ? <p>Analysing the template…</p>
        : (
          <div className={`${card} overflow-x-auto`}>
            <ul className="space-y-3">
              {t.sections.map((s) => (
                <li key={s.id}><strong>{s.heading}</strong> <span className="text-sm text-slate-500">({s.kind})</span><p className="text-sm text-slate-600">{s.hint}</p></li>
              ))}
            </ul>
            <Link className="inline-block rounded bg-accent px-4 py-2 text-white" to={`/templates/${t.id}/event`}>Add event files</Link>
          </div>
        )}
    </>
  )
}
