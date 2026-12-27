import type { BackendReport, BackendTemplateSchema, Report, Status, Template } from './types'

const configuredBase = import.meta.env.VITE_API_URL?.trim()
const BASE = (configuredBase || 'http://localhost:8000').replace(/\/+$/, '')

export const AUTH = false
export const getToken = () => sessionStorage.getItem('token')
export const setToken = (t: string | null) => (t ? sessionStorage.setItem('token', t) : sessionStorage.removeItem('token'))

export class ApiError extends Error {
  code: string
  status: number
  details: Record<string, unknown>

  constructor(message: string, code: string, status: number, details: Record<string, unknown>) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.details = details
  }
}

async function request(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers)
  if (!(init.body instanceof FormData) && init.body != null && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const response = await fetch(`${BASE}${path}`, { ...init, headers })
  if (!response.ok) {
    const body = await response.json().catch(() => null) as
      | { code?: string; message?: string; details?: Record<string, unknown> }
      | null
    throw new ApiError(
      body?.message ?? `Request failed (${response.status})`,
      body?.code ?? 'http_error',
      response.status,
      body?.details ?? {},
    )
  }
  return response
}

const get = async <T>(path: string, init?: RequestInit): Promise<T> =>
  (await request(path, init)).json() as Promise<T>

const json = (method: string, body: unknown): RequestInit => ({
  method,
  body: JSON.stringify(body),
})

export const login = async (_email: string, _password: string) => {
  throw new ApiError('Authentication is not implemented by the backend.', 'authentication_not_supported', 501, {})
}

export const listTemplates = async (): Promise<Template[]> => {
  const records = await get<Array<{ id: string; name: string; status: Status; source_format: 'docx' | 'pdf'; file_id: string }>>('/templates')
  return records.map((record) => ({
    id: record.id,
    title: record.name,
    status: record.status,
    source_format: record.source_format,
    sections: [],
  }))
}

export const getTemplate = async (id: string): Promise<Template> => {
  const record = await get<{ id: string; name: string; status: Status; source_format: 'docx' | 'pdf'; file_id: string }>(`/templates/${id}`)
  let sections: Template['sections'] = []
  if (record.status === 'completed') {
    const schema = await get<{ definition: BackendTemplateSchema }>(`/templates/${id}/schemas/latest`)
    sections = schema.definition.document.sections.map((section) => {
      const kind = section.content_types.includes('table')
        ? 'table'
        : section.content_types.includes('image_grid')
          ? 'image_grid'
          : section.content_types.includes('statistics')
            ? 'statistics'
            : section.content_types.includes('key_value')
              ? 'fields'
              : 'text'
      return {
        id: section.id,
        heading: section.heading ?? section.semantic_type.replaceAll('_', ' '),
        hint: section.semantic_type.replaceAll('_', ' '),
        kind,
        labels: section.fields.map((field) => field.label),
        required: section.required,
      }
    })
  }
  return {
    id: record.id,
    title: record.name,
    status: record.status,
    source_format: record.source_format,
    sections,
  }
}

export const uploadTemplate = async (data: FormData): Promise<Template> => {
  const file = data.get('file')
  if (!(file instanceof File)) throw new ApiError('A DOCX or PDF template file is required.', 'missing_template_file', 422, {})
  if (!data.has('name')) {
    data.set('name', file.name.replace(/\.[^.]+$/, '') || 'Activity report')
  }
  const record = await get<{ id: string; name: string; status: Status; source_format: 'docx' | 'pdf'; file_id: string }>(
    '/templates',
    { method: 'POST', body: data },
  )
  return getTemplate(record.id)
}

async function appendSubmissionFile(
  submissionId: string,
  role: 'event_document' | 'attendance' | 'feedback' | 'image',
  file: File,
) {
  const form = new FormData()
  form.set('file', file)
  return get<unknown>(`/submissions/${submissionId}/files?role=${role}`, {
    method: 'POST',
    body: form,
  })
}

export async function createReport(templateId: string, data: FormData): Promise<Report> {
  const submission = await get<{ id: string; status: Status }>('/submissions', { method: 'POST' })
  const eventDetails: Record<string, unknown> = {}
  for (const key of ['event_name', 'event_date', 'venue', 'description', 'objectives']) {
    const value = data.get(key)
    if (typeof value === 'string' && value.trim()) eventDetails[key] = value.trim()
  }
  await get<unknown>(`/submissions/${submission.id}/event-details`, json('PUT', { details: eventDetails }))

  for (const [fieldName, role] of [
    ['event_documents', 'event_document'],
  ] as const) {
    for (const entry of data.getAll(fieldName)) {
      if (entry instanceof File && entry.size > 0) {
        await appendSubmissionFile(submission.id, role, entry)
      }
    }
  }

  for (const [fieldName, role] of [
    ['attendance', 'attendance'],
    ['feedback', 'feedback'],
  ] as const) {
    for (const entry of data.getAll(fieldName)) {
      if (entry instanceof File && entry.size > 0) {
        const uploaded = await appendSubmissionFile(submission.id, role, entry) as { id: string }
        const processPath = role === 'attendance'
          ? `/submissions/${submission.id}/attendance/${uploaded.id}`
          : `/submissions/${submission.id}/feedback/${uploaded.id}`
        await get<unknown>(processPath, { method: 'POST' })
      }
    }
  }

  const images = data.getAll('images').filter((entry): entry is File => entry instanceof File && entry.size > 0)
  if (images.length) {
    const imageForm = new FormData()
    for (const image of images) imageForm.append('files', image)
    await get<unknown>(`/submissions/${submission.id}/images`, { method: 'POST', body: imageForm })
  }

  return getReportFromBackend(await get<BackendReport>(
    `/reports/templates/${templateId}/submissions/${submission.id}`,
    { method: 'POST' },
  ))
}

export const getReport = async (id: string): Promise<Report> =>
  getReportFromBackend(await get<BackendReport>(`/reports/${id}`))

function getReportFromBackend(report: BackendReport): Report {
  const eventData = report.event_data
  const sections = report.mapping?.sections.map((section) => {
    const textParts: string[] = []
    for (const assignment of section.field_assignments) {
      const detailKey = assignment.source.detail_key
      if (assignment.source.kind === 'detail' && detailKey && eventData?.details[detailKey]) {
        const value = eventData.details[detailKey].value
        if (value.kind === 'text' || value.kind === 'integer') textParts.push(String(value.value ?? ''))
        if (value.kind === 'date') textParts.push(String(value.value ?? ''))
        if (value.kind === 'date_range') textParts.push(`${value.start ?? ''} - ${value.end ?? ''}`)
      }
    }

    const table: string[][] | undefined = section.column_assignments.length && eventData?.attendance
      ? [
          section.column_assignments
            .sort((a, b) => a.template_column_index - b.template_column_index)
            .map((column) => eventData.attendance!.columns.find((item) => item.key === column.attendance_column_key)?.header ?? ''),
          ...eventData.attendance.records.map((record) =>
            section.column_assignments
              .sort((a, b) => a.template_column_index - b.template_column_index)
              .map((column) => record.values[column.attendance_column_key ?? ''] ?? ''),
          ),
        ]
      : undefined

    const stats: Record<string, number> | undefined = eventData?.attendance
      ? Object.fromEntries(
          Object.entries(eventData.attendance.statistics).filter((entry): entry is [string, number] => typeof entry[1] === 'number'),
        )
      : undefined

    return {
      section_id: section.section_id,
      heading: section.section_id.replaceAll('_', ' '),
      text: textParts.join('\n'),
      confidence: section.confidence,
      sources: [],
      table,
      stats,
      images: [],
    }
  }) ?? []

  const issues = (report.validation?.issues ?? []).map((issue) => ({
    severity: issue.severity,
    message: issue.message,
    section_id: issue.section_id,
    field_key: issue.field_key,
  }))

  return {
    id: report.id,
    status: report.status,
    sections,
    issues,
    draft_docx_key: report.draft_docx_key,
    draft_pdf_key: report.draft_pdf_key,
    final_docx_key: report.final_docx_key,
    final_pdf_key: report.final_pdf_key,
    pdf_status: report.pdf_status,
  }
}

export const saveReport = async (report: Report): Promise<Report> => {
  const backend = await get<BackendReport>(`/reports/${report.id}`)
  const eventData = structuredClone(backend.event_data)
  if (!eventData) throw new ApiError('The report has no editable Event Data.', 'event_data_missing', 409, {})

  for (const section of report.sections) {
    const mappingSection = backend.mapping?.sections.find((item) => item.section_id === section.section_id)
    for (const assignment of mappingSection?.field_assignments ?? []) {
      const detailKey = assignment.source.detail_key
      if (assignment.source.kind === 'detail' && detailKey && eventData.details[detailKey]) {
        eventData.details[detailKey].value = { kind: 'text', value: section.text }
      }
    }
  }

  const saved = await get<BackendReport>(
    `/reports/${report.id}/review`,
    json('PUT', { event_data: eventData }),
  )
  return getReportFromBackend(saved)
}

export const approveReport = async (id: string): Promise<Report> =>
  getReportFromBackend(await get<BackendReport>(`/reports/${id}/approve`, { method: 'POST' }))

export const previewReport = async (id: string) => {
  const report = await get<BackendReport>(`/reports/${id}`)
  const format = report.draft_pdf_key ? 'draft-pdf' : report.final_pdf_key ? 'final-pdf' : null
  if (!format) throw new ApiError('A PDF preview is not available. LibreOffice may not be configured.', 'pdf_preview_unavailable', 404, {})
  const response = await request(`/reports/${id}/download/${format}`)
  return URL.createObjectURL(await response.blob())
}

export async function exportReport(id: string, format: 'docx' | 'pdf') {
  const exported = await get<BackendReport>(`/reports/${id}/export`, { method: 'POST' })
  if (format === 'pdf' && !exported.final_pdf_key) {
    throw new ApiError(
      'PDF export is unavailable. LibreOffice may not be configured.',
      'pdf_export_unavailable',
      502,
      { dependency: 'LibreOffice' },
    )
  }
  if (format === 'docx' && !exported.final_docx_key) {
    throw new ApiError('DOCX export did not produce an output file.', 'docx_export_unavailable', 502, {})
  }
  const response = await request(`/reports/${id}/download/final-${format}`)
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `report.${format}`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
