import { useState } from 'react'
import { useParams } from 'react-router-dom'
import * as api from '../api'
import { useAction, useLoad } from '../hooks'
import { card, ErrorText } from '../shared'

export function Review() {
  const { id = '' } = useParams()
  const { data: report, setData: setReport, error: loadError } = useLoad(() => api.getReport(id), id)
  const [dirty, setDirty] = useState(false)
  const [preview, setPreview] = useState('')
  const { busy, error, run } = useAction()
  if (!report) return loadError ? <ErrorText text={loadError} /> : <p>Loading draft…</p>
  if (report.status === 'generating') return <p>Writing the draft…</p>
  if (report.status === 'failed') return <ErrorText text="Generation failed. Go back to the template and try again." />

  const locked = report.status !== 'draft'
  const blocked = report.issues.some((i) => i.severity === 'error')
  const edit = (sid: string, text: string) => {
    setDirty(true)
    setReport({ ...report, sections: report.sections.map((s) => (s.section_id === sid ? { ...s, text } : s)) })
  }

  return (
    <>
      <h1>Review the draft</h1>
      {report.sections.map((s) => (
        <section key={s.section_id} className={card}>
          <h2 className="font-serif text-xl">{s.heading}</h2>
          {!s.table && <textarea aria-label={s.heading} rows={3} value={s.text} disabled={locked} onChange={(e) => edit(s.section_id, e.target.value)} />}
          {s.stats && <p>{Object.entries(s.stats).map(([k, v]) => `${k.replaceAll('_', ' ')}: ${v}`).join(', ')}</p>}
          {s.table && (
            <div className="overflow-x-auto"><table className="w-full"><tbody>
              {s.table.map((row, i) => <tr key={i} className={i ? '' : 'font-semibold'}>{row.map((c, j) => <td key={j} className="border border-slate-300 p-1">{c}</td>)}</tr>)}
            </tbody></table></div>
          )}
          <div className="grid grid-cols-2 gap-2">
            {s.images?.map((im) => <figure key={im.url}><img src={im.url} alt={im.caption} /><figcaption>{im.caption}</figcaption></figure>)}
          </div>
          <p className="text-sm text-slate-600">Source: {s.sources.join(', ')}</p>
          {report.issues.filter((i) => i.section_id === s.section_id).map((i) => (
            <p key={i.message} className={i.severity === 'error' ? 'text-red-700' : 'text-amber-700'}>{i.message}</p>
          ))}
        </section>
      ))}
      <div className={card}>
        {report.issues.filter((i) => !i.section_id).map((i) => <p key={i.message}>{i.message}</p>)}
        <ErrorText text={error} />
        <div className="flex flex-wrap gap-3">
          <button disabled={busy || locked || !dirty} onClick={() => run(async () => { setReport(await api.saveReport(report)); setDirty(false) })}>Save changes</button>
          <button className="bg-stamp" disabled={busy || locked || dirty || blocked} onClick={() => run(async () => setReport(await api.approveReport(report.id)))}>{locked ? 'Approved' : 'Approve report'}</button>
          <button disabled={busy || dirty} onClick={() => run(async () => setPreview(await api.previewReport(report.id)))}>Preview PDF</button>
          {(['docx', 'pdf'] as const).map((f) => <button key={f} disabled={busy || !locked} onClick={() => run(() => api.exportReport(report.id, f))}>Download {f.toUpperCase()}</button>)}
        </div>
        {preview && <iframe title="Report preview" src={preview} className="h-[70vh] w-full" />}
      </div>
    </>
  )
}
