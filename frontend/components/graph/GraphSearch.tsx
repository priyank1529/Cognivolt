'use client'

import { useState, useEffect, useCallback } from 'react'
import { Search, X } from 'lucide-react'
import { useGraphStore } from '@/stores/graph'
import MiniSearch from 'minisearch'
import { searchResultLimit } from '@/lib/graphConstants'

export default function GraphSearch() {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<string[]>([])
  const [showResults, setShowResults] = useState(false)

  const sigmaGraph = useGraphStore((s) => s.sigmaGraph)
  const searchEngine = useGraphStore((s) => s.searchEngine)
  const setSearchEngine = useGraphStore((s) => s.setSearchEngine)
  const setFocusedNode = useGraphStore((s) => s.setFocusedNode)
  const setSelectedNode = useGraphStore((s) => s.setSelectedNode)

  // Build search engine when graph changes
  useEffect(() => {
    if (!sigmaGraph || sigmaGraph.order === 0) return

    const engine = new MiniSearch<{ id: string; label: string }>({
      idField: 'id',
      fields: ['label'],
      searchOptions: { prefix: true, fuzzy: 0.2 },
    })

    const docs = sigmaGraph
      .nodes()
      .filter((id) => sigmaGraph.hasNode(id))
      .map((id) => ({
        id,
        label: sigmaGraph.getNodeAttribute(id, 'label') ?? id,
      }))

    if (docs.length > 0) engine.addAll(docs)
    setSearchEngine(engine)
  }, [sigmaGraph, setSearchEngine])

  const search = useCallback(
    (q: string) => {
      if (!sigmaGraph || !searchEngine) return []
      if (!q.trim()) {
        return sigmaGraph.nodes().slice(0, searchResultLimit)
      }
      const hits = searchEngine.search(q)
      return hits
        .filter((r: { id: string }) => sigmaGraph.hasNode(r.id))
        .map((r: { id: string }) => r.id)
        .slice(0, searchResultLimit)
    },
    [sigmaGraph, searchEngine]
  )

  const handleChange = (q: string) => {
    setQuery(q)
    setResults(search(q))
    setShowResults(true)
  }

  const selectNode = (id: string) => {
    setSelectedNode(id, true)
    const label = sigmaGraph?.getNodeAttribute(id, 'label') ?? id
    setQuery(label)
    setShowResults(false)
  }

  const clear = () => {
    setQuery('')
    setResults([])
    setShowResults(false)
    setSelectedNode(null)
    setFocusedNode(null)
  }

  return (
    <div className="relative">
      <div className="flex items-center gap-1 bg-white/80 dark:bg-gray-900/80 backdrop-blur border border-gray-200 dark:border-gray-700 rounded-xl px-2 h-9 w-48 shadow-sm">
        <Search className="w-3.5 h-3.5 text-gray-400 flex-shrink-0" />
        <input
          value={query}
          onChange={(e) => handleChange(e.target.value)}
          onFocus={() => { if (query) setShowResults(true) }}
          placeholder="Search nodes…"
          className="flex-1 bg-transparent text-sm text-gray-700 dark:text-gray-200 outline-none placeholder:text-gray-400"
        />
        {query && (
          <button onClick={clear} className="text-gray-400 hover:text-gray-600">
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {showResults && results.length > 0 && (
        <div className="absolute top-full mt-1 left-0 w-64 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-xl shadow-lg py-1 max-h-52 overflow-y-auto z-20">
          {results.map((id) => {
            const label = sigmaGraph?.getNodeAttribute(id, 'label') ?? id
            const color = sigmaGraph?.getNodeAttribute(id, 'color') ?? '#6B7280'
            return (
              <button
                key={id}
                onMouseDown={() => selectNode(id)}
                className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-gray-50 dark:hover:bg-gray-700 text-left"
              >
                <span
                  className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                  style={{ backgroundColor: color }}
                />
                <span className="text-sm text-gray-700 dark:text-gray-200 truncate">{label}</span>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
