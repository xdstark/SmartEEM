export interface DatasetSummary {
  sample_id: string
  source_name: string
  instrument_type: string
  format_id: string
  roi_bounds?: [number, number, number, number] | null
  has_roi: boolean
  has_aligned: boolean
  grid_audit: Record<string, any>
}

export interface WorkspaceSummary {
  workspace_id: string
  project_name: string
  project_label: string
  project_dirty: boolean
  last_saved_at?: string | null
  autosave_available: boolean
  dataset_count: number
  parser_messages: string[]
  alignment_required: boolean
  alignment_confirmed: boolean
  alignment_profile: Record<string, any>
  alignment_summary: Record<string, any>
  active_data_space: string
  processing: {
    clip_enabled: boolean
    clip_threshold: number
    roi_enabled: boolean
    roi_bounds?: [number, number, number, number] | null
  }
  sample_ids: string[]
  uploaded_files: Array<{
    name: string
    size_bytes: number
    size_kb: number
  }>
}

export interface WorkspacePayload {
  workspace: WorkspaceSummary
  datasets: DatasetSummary[]
  aux_files: Array<Record<string, unknown>>
  script_feature_sets?: Array<Record<string, any>>
  frontend_state?: Record<string, any>
  analysis_state?: Record<string, any>
}

export interface TablePayload {
  columns: string[]
  rows: Record<string, unknown>[]
  row_count: number
}

export type Locale = 'en' | 'zh-CN'

export interface AppearanceState {
  locale: Locale
  uiTheme: 'light' | 'dark' | 'scientific'
  primaryColor: string
  plotTemplate: string
  colorScale: string
  fontFamily: string
  baseFontSize: number
  titleFontSize: number
  axisFontSize: number
}

export interface ScriptFeatureSetPayload {
  feature_set_id: string
  name: string
  description: string
  scope_region: 'full' | 'roi'
  created_at: string
  updated_at: string
  aux_dependencies: Array<Record<string, any>>
  dependency_status: string
  column_schema: string[]
  sample_coverage: number
  row_count: number
  code: string
  summaries: string[]
  table?: TablePayload
}

export interface EvidenceCard {
  source_type: string
  source_label: string
  module_name?: string
  scope?: string
  sample_ids?: string[]
  attachment_name?: string
  confidence_note?: string
}

export interface ChatMessagePayload {
  role: string
  content: string
  created_at?: string
  evidence_cards?: EvidenceCard[]
}

export interface ChatSessionPayload {
  session_id: string
  title: string
  title_mode: string
  messages: ChatMessagePayload[]
  selected_block_ids: string[]
  attachment_ids: string[]
  web_enabled: boolean
  created_at?: string
  updated_at?: string
  last_active_at?: string
}

export interface ChatAttachmentPayload {
  attachment_id: string
  session_id: string
  name: string
  mime_type: string
  size: number
  content_hash?: string
  parsed_summary?: string
  preview_rows?: Record<string, unknown>[]
  preview_columns?: string[]
  created_at?: string
  attachment_kind?: string
}

export interface AIContextBlockPayload {
  block_id: string
  block_type: string
  source_module: string
  title: string
  scope_region: string
  summary_text: string
  table_excerpt?: Record<string, unknown>[]
  table_columns?: string[]
  figure_refs?: Record<string, unknown>[]
  sample_ids?: string[]
  created_at?: string
}
