import { type FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import * as api from '../api'
import { useAction, useLoad } from '../hooks'
import { card, ErrorText, checkFileSizes } from '../shared'

const uploads = [
  ['event_documents', 'Event documents and certificates', '.docx,.pdf,.png,.jpg,.jpeg'],
  ['attendance', 'Attendance sheet', '.xlsx,.csv'],
  ['feedback', 'Feedback sheet', '.xlsx,.csv'],
  ['images', 'Activity photographs', '.png,.jpg,.jpeg'],
]
const EventInputs = () => (
  <>
    <label className="block">Event name<input name="event_name" required /></label>
    <label className="block">Date<input name="event_date" type="date" required /></label>
    <label className="block">Venue<input name="venue" required /></label>
    <label className="block">Description<textarea name="description" rows={4} /></label>
    <label className="block">Objectives<textarea name="objectives" rows={3} /></label>
    {uploads.map(([name, label, accept]) => (
      <label key={name} className="block">{label}<input name={name} type="file" accept={accept} multiple /></label>
    ))}
  </>
)

export function EventDetails() {
  const { id = '' } = useParams()
  const go = useNavigate()
  const { data: t, error: loadError } = useLoad(() => api.getTemplate(id), id)
  const { busy, error, run } = useAction()
  if (!t) return loadError ? <ErrorText text={loadError} /> : <p>Loading template…</p>
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    run(async () => {
      checkFileSizes(form)
      go(`/reports/${(await api.createReport(id, form)).id}`)
    })
  }
  return (
    <>
      <h1>Add event details</h1>
      <form onSubmit={submit} className={card}>
        <EventInputs />
        <ErrorText text={error} />
        <button disabled={busy}>{busy ? 'Generating…' : 'Create draft'}</button>
      </form>
    </>
  )
}
