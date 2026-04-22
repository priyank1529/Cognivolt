'use client'

import { useState, useCallback } from 'react'
import { useSigma } from '@react-sigma/core'
import { useLayoutCircular } from '@react-sigma/layout-circular'
import { useLayoutForceAtlas2 } from '@react-sigma/layout-forceatlas2'
import { useLayoutRandom } from '@react-sigma/layout-random'
import { animateNodes } from 'sigma/utils'
import { LayoutGrid } from 'lucide-react'
import { useGraphSettings } from '@/stores/graphSettings'

type LayoutName = 'Circular' | 'ForceAtlas2' | 'Random'

export default function LayoutsControl() {
  const sigma = useSigma()
  const [open, setOpen] = useState(false)
  const maxIterations = useGraphSettings((s) => s.graphLayoutMaxIterations)

  const { positions: circularPositions } = useLayoutCircular()
  const { positions: forceAtlas2Positions } = useLayoutForceAtlas2({ iterations: maxIterations })
  const { positions: randomPositions } = useLayoutRandom()

  const layouts: Record<LayoutName, { label: string; positions: () => Record<string, Record<string, number>> }> = {
    Circular: { label: 'Circular', positions: circularPositions },
    ForceAtlas2: { label: 'Force Atlas 2', positions: forceAtlas2Positions },
    Random: { label: 'Random', positions: randomPositions },
  }

  const runLayout = useCallback(
    (name: LayoutName) => {
      try {
        const graph = sigma.getGraph()
        if (!graph || graph.order === 0) return
        const pos = layouts[name].positions() as Record<string, { x: number; y: number }>
        animateNodes(graph, pos, { duration: 400 })
      } catch (e) {
        console.error('Layout error:', e)
      } finally {
        setOpen(false)
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sigma, layouts]
  )

  return (
    <div className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        title="Change layout"
        className="flex items-center justify-center w-9 h-9 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-600 dark:text-gray-300 transition-colors"
      >
        <LayoutGrid className="w-4 h-4" />
      </button>

      {open && (
        <div className="absolute left-full top-0 ml-2 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg shadow-lg py-1 min-w-36 z-20">
          {(Object.keys(layouts) as LayoutName[]).map((name) => (
            <button
              key={name}
              onClick={() => runLayout(name)}
              className="w-full text-left px-3 py-1.5 text-sm hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-700 dark:text-gray-200"
            >
              {layouts[name].label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
