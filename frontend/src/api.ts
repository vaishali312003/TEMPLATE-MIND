import type { Report, Status, Template } from './types'

const BASE = import.meta.env.VITE_API_URL
export const AUTH = import.meta.env.VITE_AUTH !== 'off'
export const getToken = () => sessionStorage.getItem('token')
export const setToken = (t: string | null) => (t ? sessionStorage.setItem('token', t) : sessionStorage.removeItem('token'))

async function request(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const res = await fetch(`${BASE}/api/v1${path}`, { ...init, headers })
  if (res.status === 401 && token) {
    setToken(null)
    window.location.assign('/login')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(body?.message ?? `Request failed (${res.status})`)
  }
  return res
}
const get = async <T>(path: string, init?: RequestInit): Promise<T> => (await request(path, init)).json()
const json = (method: string, body: unknown): RequestInit => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const login = async (email: string, password: string) =>
  (await get<{ access_token: string }>('/auth/login', json('POST', { email, password }))).access_token

export const listTemplates = () => get<Template[]>('/templates')
export const getTemplate = (id: string) => get<Template>(`/templates/${id}`)
export const uploadTemplate = (data: FormData) => get<Template>('/templates', { method: 'POST', body: data })
export async function createReport(templateId: string, data: FormData) {
  data.set('template_id', templateId)
  type Submission = { id: string; status: Status }
  let submission = await get<Submission>('/event-submissions', { method: 'POST', body: data })
  for (let i = 0; submission.status === 'pending' || submission.status === 'processing'; i++) {
    if (i > 150) throw new Error('Processing is taking too long. Try again later.')
    await new Promise((r) => setTimeout(r, 2000))
    submission = await get<Submission>(`/event-submissions/${submission.id}`)
  }
  if (submission.status === 'failed') throw new Error('The files could not be processed.')
  return get<Report>('/reports', json('POST', { template_id: templateId, event_submission_id: submission.id }))
}

export const getReport = (id: string) => get<Report>(`/reports/${id}`)
export const saveReport = (r: Report) => get<Report>(`/reports/${r.id}`, json('PATCH', r))
export const approveReport = (id: string) => get<Report>(`/reports/${id}/approve`, { method: 'POST' })
export const previewReport = async (id: string) => URL.createObjectURL(await (await request(`/reports/${id}/preview`)).blob())

export async function exportReport(id: string, format: 'docx' | 'pdf') {
  const blob = await (await request(`/reports/${id}/export?format=${format}`)).blob()
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `report.${format}`
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
