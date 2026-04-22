'use client'

import dynamic from 'next/dynamic'
import { Map } from 'lucide-react'
import { useGraphSettings } from '@/stores/graphSettings'

// GraphViewer uses browser-only APIs (WebGL, window) — load client-side only
const GraphViewer = dynamic(
  () => import('@/components/graph/GraphViewer'),
  { ssr: false, loading: () => <GraphSkeleton /> }
)

function GraphSkeleton() {
  return (
    <div className="flex h-full w-full items-center justify-center bg-gray-50 dark:bg-gray-900">
      <div className="h-8 w-8 animate-spin rounded-full border-4 border-indigo-600 border-t-transparent" />
    </div>
  )
}

export default function GraphPage() {
  const showLegend = useGraphSettings((s) => s.showLegend)
  const setShowLegend = useGraphSettings((s) => s.setShowLegend)
  const showPropertyPanel = useGraphSettings((s) => s.showPropertyPanel)
  const setShowPropertyPanel = useGraphSettings((s) => s.setShowPropertyPanel)
  const showNodeSearchBar = useGraphSettings((s) => s.showNodeSearchBar)
  const setShowNodeSearchBar = useGraphSettings((s) => s.setShowNodeSearchBar)

  return (
    <div className="flex flex-col h-[calc(100vh-0px)]" style={{ height: '100dvh' }}>
      {/* Header */}
      <div className="flex items-center justify-between px-5 py-3 border-b border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 flex-shrink-0">
        <div className="flex items-center gap-2">
          <Map className="w-5 h-5 text-indigo-600" />
          <h1 className="font-semibold text-gray-800 dark:text-gray-100">Knowledge Graph</h1>
        </div>

        {/* Toggle controls */}
        <div className="flex items-center gap-3 text-sm">
          <label className="flex items-center gap-1.5 cursor-pointer select-none text-gray-600 dark:text-gray-300">
            <input
              type="checkbox"
              checked={showNodeSearchBar}
              onChange={(e) => setShowNodeSearchBar(e.target.checked)}
              className="accent-indigo-600"
            />
            Search
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer select-none text-gray-600 dark:text-gray-300">
            <input
              type="checkbox"
              checked={showLegend}
              onChange={(e) => setShowLegend(e.target.checked)}
              className="accent-indigo-600"
            />
            Legend
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer select-none text-gray-600 dark:text-gray-300">
            <input
              type="checkbox"
              checked={showPropertyPanel}
              onChange={(e) => setShowPropertyPanel(e.target.checked)}
              className="accent-indigo-600"
            />
            Properties
          </label>
        </div>
      </div>

      {/* Graph canvas — takes remaining height */}
      <div className="relative flex-1 min-h-0">
        <GraphViewer />
      </div>
    </div>
  )
}
