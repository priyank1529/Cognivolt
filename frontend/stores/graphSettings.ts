import { create } from 'zustand'
import { persist, createJSONStorage } from 'zustand/middleware'

type Theme = 'dark' | 'light' | 'system'

interface GraphSettingsStore {
  theme: Theme
  setTheme: (t: Theme) => void

  showPropertyPanel: boolean
  setShowPropertyPanel: (v: boolean) => void

  showNodeSearchBar: boolean
  setShowNodeSearchBar: (v: boolean) => void

  showLegend: boolean
  setShowLegend: (v: boolean) => void

  showNodeLabel: boolean
  setShowNodeLabel: (v: boolean) => void

  showEdgeLabel: boolean
  setShowEdgeLabel: (v: boolean) => void

  enableNodeDrag: boolean
  setEnableNodeDrag: (v: boolean) => void

  enableHideUnselectedEdges: boolean
  setEnableHideUnselectedEdges: (v: boolean) => void

  enableEdgeEvents: boolean
  setEnableEdgeEvents: (v: boolean) => void

  graphLayoutMaxIterations: number
  setGraphLayoutMaxIterations: (n: number) => void
}

export const useGraphSettings = create<GraphSettingsStore>()(
  persist(
    (set) => ({
      theme: 'system',
      setTheme: (theme) => set({ theme }),

      showPropertyPanel: false,
      setShowPropertyPanel: (v) => set({ showPropertyPanel: v }),

      showNodeSearchBar: true,
      setShowNodeSearchBar: (v) => set({ showNodeSearchBar: v }),

      showLegend: true,
      setShowLegend: (v) => set({ showLegend: v }),

      showNodeLabel: true,
      setShowNodeLabel: (v) => set({ showNodeLabel: v }),

      showEdgeLabel: false,
      setShowEdgeLabel: (v) => set({ showEdgeLabel: v }),

      enableNodeDrag: true,
      setEnableNodeDrag: (v) => set({ enableNodeDrag: v }),

      enableHideUnselectedEdges: true,
      setEnableHideUnselectedEdges: (v) => set({ enableHideUnselectedEdges: v }),

      enableEdgeEvents: true,
      setEnableEdgeEvents: (v) => set({ enableEdgeEvents: v }),

      graphLayoutMaxIterations: 15,
      setGraphLayoutMaxIterations: (n) => set({ graphLayoutMaxIterations: n }),
    }),
    {
      name: 'cognivault-graph-settings',
      storage: createJSONStorage(() => localStorage),
      version: 1,
    }
  )
)
