import { create } from 'zustand'
import { DirectedGraph } from 'graphology'
import MiniSearch from 'minisearch'

// ── Raw API types ─────────────────────────────────────────────────────────────

export interface RawNode {
  id: string
  label: string
  actionType: string | null
  summary: string | null
  entities: Record<string, unknown> | null
  edgeCount: number
  createdAt: string
}

export interface RawEdge {
  id: string
  source: string
  target: string
  edgeType: string
  weight: number
  sharedEntity: string | null
}

// Graphology node/edge attribute types
export interface NodeAttributes {
  label: string
  color: string
  size: number
  x: number
  y: number
  highlighted?: boolean
  actionType: string | null
  summary: string | null
  entities: Record<string, unknown> | null
  edgeCount: number
  labelColor?: string
  borderColor?: string
}

export interface EdgeAttributes {
  label: string
  color: string
  size: number
  edgeType: string
  weight: number
  sharedEntity: string | null
  hidden?: boolean
  labelColor?: string
}

// ── Store ─────────────────────────────────────────────────────────────────────

interface GraphStore {
  // Interaction state
  selectedNode: string | null
  focusedNode: string | null
  selectedEdge: string | null
  focusedEdge: string | null
  moveToSelectedNode: boolean

  // Data state
  sigmaGraph: DirectedGraph<NodeAttributes, EdgeAttributes> | null
  sigmaInstance: unknown
  searchEngine: MiniSearch | null
  isFetching: boolean
  isEmpty: boolean

  // Actions
  setSelectedNode: (id: string | null, move?: boolean) => void
  setFocusedNode: (id: string | null) => void
  setSelectedEdge: (id: string | null) => void
  setFocusedEdge: (id: string | null) => void
  clearSelection: () => void
  setSigmaGraph: (g: DirectedGraph<NodeAttributes, EdgeAttributes> | null) => void
  setSigmaInstance: (instance: unknown) => void
  setSearchEngine: (engine: MiniSearch | null) => void
  resetSearchEngine: () => void
  setIsFetching: (v: boolean) => void
  setIsEmpty: (v: boolean) => void
  reset: () => void
}

export const useGraphStore = create<GraphStore>()((set) => ({
  selectedNode: null,
  focusedNode: null,
  selectedEdge: null,
  focusedEdge: null,
  moveToSelectedNode: false,
  sigmaGraph: null,
  sigmaInstance: null,
  searchEngine: null,
  isFetching: false,
  isEmpty: false,

  setSelectedNode: (id, move = false) =>
    set({ selectedNode: id, moveToSelectedNode: move }),
  setFocusedNode: (id) => set({ focusedNode: id }),
  setSelectedEdge: (id) => set({ selectedEdge: id }),
  setFocusedEdge: (id) => set({ focusedEdge: id }),
  clearSelection: () =>
    set({ selectedNode: null, focusedNode: null, selectedEdge: null, focusedEdge: null }),
  setSigmaGraph: (g) => set({ sigmaGraph: g }),
  setSigmaInstance: (instance) => set({ sigmaInstance: instance }),
  setSearchEngine: (engine) => set({ searchEngine: engine }),
  resetSearchEngine: () => set({ searchEngine: null }),
  setIsFetching: (v) => set({ isFetching: v }),
  setIsEmpty: (v) => set({ isEmpty: v }),
  reset: () =>
    set({
      selectedNode: null,
      focusedNode: null,
      selectedEdge: null,
      focusedEdge: null,
      sigmaGraph: null,
      searchEngine: null,
      moveToSelectedNode: false,
      isEmpty: false,
    }),
}))
