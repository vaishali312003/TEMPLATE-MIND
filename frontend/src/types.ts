export type Status = 'pending' | 'processing' | 'completed' | 'failed'
export type Section = { id: string; heading: string; hint: string; kind: 'text' | 'fields' | 'table'; labels: string[]; required: boolean }
export type Template = { id: string; title: string; status: Status; sections: Section[] }
export type Draft = { section_id: string; heading: string; text: string; confidence: number; sources: string[]; table?: string[][]; stats?: Record<string, number>; images?: { url: string; caption: string }[] }
export type Issue = { severity: 'error' | 'warning'; message: string; section_id?: string }
export type Report = { id: string; status: 'generating' | 'draft' | 'approved' | 'exported' | 'failed'; sections: Draft[]; issues: Issue[] }
