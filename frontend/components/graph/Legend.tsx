'use client'

import { EDGE_TYPE_COLORS, EDGE_TYPE_LABELS, ACTION_TYPE_COLORS } from '@/lib/graphConstants'

export default function Legend() {
  const edgeTypes = Object.keys(EDGE_TYPE_LABELS) as (keyof typeof EDGE_TYPE_LABELS)[]
  const actionTypes = ['READ', 'EXPERIMENT', 'IMPLEMENT', 'SHARE']

  return (
    <div className="bg-white/80 dark:bg-gray-900/80 backdrop-blur border border-gray-200 dark:border-gray-700 rounded-xl p-3 shadow-sm text-xs min-w-40">
      <p className="font-semibold text-gray-700 dark:text-gray-200 mb-2">Edge types</p>
      <div className="space-y-1 mb-3">
        {edgeTypes.map((type) => (
          <div key={type} className="flex items-center gap-2">
            <span
              className="w-4 h-0.5 rounded"
              style={{ backgroundColor: EDGE_TYPE_COLORS[type] }}
            />
            <span className="text-gray-600 dark:text-gray-300">{EDGE_TYPE_LABELS[type]}</span>
          </div>
        ))}
      </div>

      <p className="font-semibold text-gray-700 dark:text-gray-200 mb-2">Node types</p>
      <div className="space-y-1">
        {actionTypes.map((type) => (
          <div key={type} className="flex items-center gap-2">
            <span
              className="w-2.5 h-2.5 rounded-full"
              style={{ backgroundColor: ACTION_TYPE_COLORS[type] }}
            />
            <span className="text-gray-600 dark:text-gray-300 capitalize">{type.toLowerCase()}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
