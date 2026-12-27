export type Status = 'pending' | 'processing' | 'completed' | 'failed'
<<<<<<< HEAD
export type Section = { id: string; heading: string; hint: string; kind: 'text' | 'fields' | 'table'; labels: string[]; required: boolean }
export type Template = { id: string; title: string; status: Status; sections: Section[] }
export type Draft = { section_id: string; heading: string; text: string; confidence: number; sources: string[]; table?: string[][]; stats?: Record<string, number>; images?: { url: string; caption: string }[] }
export type Issue = { severity: 'error' | 'warning'; message: string; section_id?: string }
export type Report = { id: string; status: 'generating' | 'draft' | 'approved' | 'exported' | 'failed'; sections: Draft[]; issues: Issue[] }
=======

export type Section = {
  id: string
  heading: string
  hint: string
  kind: 'text' | 'fields' | 'table' | 'image_grid' | 'statistics'
  labels: string[]
  required: boolean
}

export type Template = {
  id: string
  title: string
  status: Status
  source_format: 'docx' | 'pdf'
  sections: Section[]
}

export type Draft = {
  section_id: string
  heading: string
  text: string
  confidence: number
  sources: string[]
  table?: string[][]
  stats?: Record<string, number>
  images?: { url: string; caption: string }[]
}

export type Issue = {
  severity: 'error' | 'warning'
  message: string
  section_id?: string
  field_key?: string
}

export type Report = {
  id: string
  status: 'generating' | 'draft' | 'approved' | 'exported' | 'failed'
  sections: Draft[]
  issues: Issue[]
  draft_docx_key?: string | null
  draft_pdf_key?: string | null
  final_docx_key?: string | null
  final_pdf_key?: string | null
  pdf_status?: string
}

export type BackendTemplateSchema = {
  document: {
    title: string
    source_format: 'docx' | 'pdf'
    fields: unknown[]
    sections: Array<{
      id: string
      semantic_type: string
      order: number
      heading: string | null
      content_types: string[]
      required: boolean
      fields: Array<{ key: string; label: string }>
      table?: { columns: Array<{ header: string }> }
    }>
  }
}

export type BackendReport = {
  id: string
  status: Report['status']
  mapping?: {
    document_field_assignments: Array<{ field_key: string; source: { kind: string; detail_key?: string } }>
    sections: Array<{
      section_id: string
      content: Array<{ kind: string }>
      field_assignments: Array<{ field_key: string; source: { kind: string; detail_key?: string } }>
      column_assignments: Array<{ template_column_index: number; source_kind: string; attendance_column_key?: string }>
      confidence: number
    }>
  } | null
  event_data?: {
    details: Record<string, {
      key: string
      label?: string
      value: { kind: 'text' | 'date' | 'date_range' | 'integer'; value?: string | number; start?: string; end?: string }
      sources: unknown[]
    }>
    attendance?: {
      columns: Array<{ key: string; header: string }>
      records: Array<{ row_number: number; values: Record<string, string | null> }>
      statistics: Record<string, number | null>
    }
    feedback?: {
      response_count: number
      overall_average_rating?: number | null
      rating_questions: Array<unknown>
      summary?: { overview: string; highlights: string[]; suggestions: string[] } | null
    }
    images?: {
      images: Array<{ id: string; caption?: string | null }>
    }
  } | null
  validation?: {
    issues: Array<{ severity: 'error' | 'warning'; origin: string; message: string; section_id?: string; field_key?: string }>
  } | null
  draft_docx_key?: string | null
  draft_pdf_key?: string | null
  final_docx_key?: string | null
  final_pdf_key?: string | null
  pdf_status?: string
}
>>>>>>> 8fb2fb8 (Integrate frontend with backend API)
