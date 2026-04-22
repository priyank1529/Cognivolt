// ── Node colours by action type ──────────────────────────────────────────────
export const ACTION_TYPE_COLORS: Record<string, string> = {
  READ: '#3B82F6',        // blue
  EXPERIMENT: '#F59E0B',  // amber
  IMPLEMENT: '#EF4444',   // red
  SHARE: '#10B981',       // emerald
  DEFAULT: '#6B7280',     // gray
}

// ── Edge colours by edge type ─────────────────────────────────────────────────
export const EDGE_TYPE_COLORS: Record<string, string> = {
  semantic: '#8B5CF6',        // violet
  shared_concept: '#10B981',  // emerald
  shared_tag: '#F59E0B',      // amber
  shared_project: '#3B82F6',  // blue
}

export const EDGE_TYPE_LABELS: Record<string, string> = {
  semantic: 'Semantic',
  shared_concept: 'Shared Concept',
  shared_tag: 'Shared Tag',
  shared_project: 'Shared Project',
}

// ── Sigma visual constants ────────────────────────────────────────────────────
export const labelColorDark = '#FFFFFF'
export const labelColorLight = '#111111'
export const labelColorHighlightedDark = '#000000'

export const nodeColorDisabled = '#D1D5DB'
export const nodeBorderColor = '#E5E7EB'
export const nodeBorderColorSelected = '#F57F17'

export const edgeColorDark = '#6B7280'
export const edgeColorSelected = '#F57F17'
export const edgeColorHighlightedDark = '#F57F17'
export const edgeColorHighlightedLight = '#F57F17'

export const minNodeSize = 4
export const maxNodeSize = 20
export const searchResultLimit = 50
