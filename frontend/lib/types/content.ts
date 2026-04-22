export type ActionType = 'READ' | 'EXPERIMENT' | 'IMPLEMENT' | 'SHARE'
export type ExtractionQuality = 'full' | 'partial' | 'metadata_only'

// All processing pipeline statuses from the backend
export type ContentStatus =
  | 'pending'
  | 'extracting'
  | 'normalising'
  | 'summarising'
  | 'extracting_entities'
  | 'classifying'
  | 'embedding'
  | 'processed'
  | 'failed'

export interface ContentItem {
  id: string
  user_id: string
  url: string | null
  title: string | null
  summary: string | null
  action_type: ActionType | null
  extraction_quality: ExtractionQuality | null
  source_type: string | null
  filename: string | null
  status: ContentStatus
  action_taken: boolean
  user_note: string | null
  error_message: string | null
  needs_chunking: boolean
  node_id: string | null
  created_at: string
  updated_at: string
}

export interface ContentListResponse {
  data: ContentItem[]
  total: number
  page: number
  page_size: number
}

export interface ContentFilters {
  page?: number
  page_size?: number
  status?: ContentStatus
  action_type?: ActionType
  search?: string
}

export interface CreateContentPayload {
  url: string
  user_note?: string
}

export interface UpdateContentPayload {
  title?: string
  user_note?: string
  action_taken?: boolean
}
