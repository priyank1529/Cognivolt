'use client'

import { useEffect, useState, useCallback, useMemo, useRef } from 'react'
import { SigmaContainer, useRegisterEvents, useSigma } from '@react-sigma/core'
import { EdgeArrowProgram, NodeCircleProgram } from 'sigma/rendering'
import { NodeBorderProgram } from '@sigma/node-border'
import { EdgeCurvedArrowProgram, createEdgeCurveProgram } from '@sigma/edge-curve'
import { DirectedGraph } from 'graphology'
import type { Settings as SigmaSettings } from 'sigma/settings'

import { useGraphStore, type NodeAttributes, type EdgeAttributes } from '@/stores/graph'
import { useGraphSettings } from '@/stores/graphSettings'
import { graphApi, type GraphNodeApiResponse, type GraphEdgeApiResponse } from '@/lib/api/client'
import { ACTION_TYPE_COLORS, EDGE_TYPE_COLORS, minNodeSize, maxNodeSize, labelColorDark, labelColorLight } from '@/lib/graphConstants'

import GraphControl from './GraphControl'
import FocusOnNode from './FocusOnNode'
import ZoomControl from './ZoomControl'
import LayoutsControl from './LayoutsControl'
import GraphSearch from './GraphSearch'
import Legend from './Legend'

import '@react-sigma/core/lib/style.css'

// ── Sigma settings factory ────────────────────────────────────────────────────

function createSigmaSettings(dark: boolean): Partial<SigmaSettings> {
  return {
    allowInvalidContainer: true,
    defaultNodeType: 'default',
    defaultEdgeType: 'curvedNoArrow',
    renderEdgeLabels: false,
    edgeProgramClasses: {
      arrow: EdgeArrowProgram,
      curvedArrow: EdgeCurvedArrowProgram,
      curvedNoArrow: createEdgeCurveProgram(),
    },
    nodeProgramClasses: {
      default: NodeBorderProgram,
      circle: NodeCircleProgram,
    },
    labelGridCellSize: 60,
    labelRenderedSizeThreshold: 12,
    enableEdgeEvents: true,
    labelColor: {
      color: dark ? labelColorDark : labelColorLight,
      attribute: 'labelColor',
    },
    edgeLabelSize: 8,
    labelSize: 12,
  }
}

// ── Drag-to-move nodes ────────────────────────────────────────────────────────

function GraphDragEvents() {
  const registerEvents = useRegisterEvents()
  const sigma = useSigma()
  const [draggedNode, setDraggedNode] = useState<string | null>(null)

  useEffect(() => {
    registerEvents({
      downNode: ({ node }) => {
        setDraggedNode(node)
        sigma.getGraph().setNodeAttribute(node, 'highlighted', true)
      },
      mousemovebody: (e) => {
        if (!draggedNode) return
        const pos = sigma.viewportToGraph(e)
        sigma.getGraph().setNodeAttribute(draggedNode, 'x', pos.x)
        sigma.getGraph().setNodeAttribute(draggedNode, 'y', pos.y)
        e.preventSigmaDefault()
        e.original.preventDefault()
        e.original.stopPropagation()
      },
      mouseup: () => {
        if (draggedNode) {
          sigma.getGraph().removeNodeAttribute(draggedNode, 'highlighted')
          setDraggedNode(null)
        }
      },
      mousedown: (e) => {
        if ((e.original as MouseEvent).buttons !== 0 && !sigma.getCustomBBox()) {
          sigma.setCustomBBox(sigma.getBBox())
        }
      },
    })
  }, [registerEvents, sigma, draggedNode])

  return null
}

// ── Graph data builder ────────────────────────────────────────────────────────

function nodeSize(edgeCount: number, maxDegree: number): number {
  if (maxDegree === 0) return minNodeSize
  return minNodeSize + (maxNodeSize - minNodeSize) * Math.sqrt(edgeCount / maxDegree)
}

function buildGraph(
  nodes: GraphNodeApiResponse[],
  edges: GraphEdgeApiResponse[]
): DirectedGraph<NodeAttributes, EdgeAttributes> {
  const graph = new DirectedGraph<NodeAttributes, EdgeAttributes>()
  const maxDegree = Math.max(...nodes.map((n) => n.edge_count), 1)

  // Assign deterministic starting positions in a circle
  nodes.forEach((node, i) => {
    const angle = (2 * Math.PI * i) / nodes.length
    const r = 10
    graph.addNode(node.id, {
      label: node.summary?.slice(0, 40) ?? `Node ${i + 1}`,
      color: ACTION_TYPE_COLORS[node.action_type ?? ''] ?? ACTION_TYPE_COLORS.DEFAULT,
      size: nodeSize(node.edge_count, maxDegree),
      x: r * Math.cos(angle),
      y: r * Math.sin(angle),
      actionType: node.action_type,
      summary: node.summary,
      entities: node.entities,
      edgeCount: node.edge_count,
    })
  })

  edges.forEach((edge) => {
    if (!graph.hasNode(edge.source_node_id) || !graph.hasNode(edge.target_node_id)) return
    try {
      graph.addDirectedEdge(edge.source_node_id, edge.target_node_id, {
        label: edge.shared_entity ?? edge.edge_type,
        color: EDGE_TYPE_COLORS[edge.edge_type] ?? '#6B7280',
        size: 1 + edge.weight * 2,
        edgeType: edge.edge_type,
        weight: edge.weight,
        sharedEntity: edge.shared_entity,
      })
    } catch {
      // duplicate edge — skip
    }
  })

  return graph
}

// ── Empty state ───────────────────────────────────────────────────────────────

function EmptyState() {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-center px-6">
      <div className="w-16 h-16 rounded-full bg-gray-100 dark:bg-gray-800 flex items-center justify-center">
        <svg className="w-8 h-8 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
            d="M12 6v6m0 0v6m0-6h6m-6 0H6" />
        </svg>
      </div>
      <div>
        <p className="font-semibold text-gray-700 dark:text-gray-200">No graph data yet</p>
        <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
          Save some content and let the AI pipeline run to build your knowledge graph.
        </p>
      </div>
    </div>
  )
}

// ── Node properties panel ─────────────────────────────────────────────────────

function PropertiesPanel() {
  const selectedNode = useGraphStore((s) => s.selectedNode)
  const sigmaGraph = useGraphStore((s) => s.sigmaGraph)

  if (!selectedNode || !sigmaGraph?.hasNode(selectedNode)) return null

  const attrs = sigmaGraph.getNodeAttributes(selectedNode)

  return (
    <div className="bg-white/90 dark:bg-gray-900/90 backdrop-blur border border-gray-200 dark:border-gray-700 rounded-xl p-4 shadow-lg text-sm max-w-xs w-72">
      <p className="font-semibold text-gray-800 dark:text-gray-100 mb-2 line-clamp-2">{attrs.label}</p>
      {attrs.actionType && (
        <span
          className="inline-block text-xs font-medium px-2 py-0.5 rounded-full text-white mb-2"
          style={{ backgroundColor: ACTION_TYPE_COLORS[attrs.actionType] ?? ACTION_TYPE_COLORS.DEFAULT }}
        >
          {attrs.actionType}
        </span>
      )}
      {attrs.summary && (
        <p className="text-gray-600 dark:text-gray-300 text-xs leading-relaxed line-clamp-4 mb-2">
          {attrs.summary}
        </p>
      )}
      {attrs.entities && Object.keys(attrs.entities).length > 0 && (
        <div className="space-y-1">
          {Object.entries(attrs.entities).map(([key, val]) => {
            if (!val || (Array.isArray(val) && val.length === 0)) return null
            return (
              <div key={key} className="text-xs">
                <span className="text-gray-400 capitalize">{key}: </span>
                <span className="text-gray-600 dark:text-gray-300">
                  {Array.isArray(val) ? val.join(', ') : String(val)}
                </span>
              </div>
            )
          })}
        </div>
      )}
      <p className="text-xs text-gray-400 mt-2">{attrs.edgeCount} connections</p>
    </div>
  )
}

// ── Main GraphViewer ──────────────────────────────────────────────────────────

export default function GraphViewer() {
  const sigmaRef = useRef<any>(null)
  const [isThemeSwitching, setIsThemeSwitching] = useState(false)
  const prevTheme = useRef('')

  const theme = useGraphSettings((s) => s.theme)
  const showNodeSearchBar = useGraphSettings((s) => s.showNodeSearchBar)
  const enableNodeDrag = useGraphSettings((s) => s.enableNodeDrag)
  const showLegend = useGraphSettings((s) => s.showLegend)
  const showPropertyPanel = useGraphSettings((s) => s.showPropertyPanel)

  const isFetching = useGraphStore((s) => s.isFetching)
  const isEmpty = useGraphStore((s) => s.isEmpty)
  const selectedNode = useGraphStore((s) => s.selectedNode)
  const focusedNode = useGraphStore((s) => s.focusedNode)
  const moveToSelectedNode = useGraphStore((s) => s.moveToSelectedNode)

  const autoFocusedNode = useMemo(() => focusedNode ?? selectedNode, [focusedNode, selectedNode])

  // Resolve effective dark/light
  const isDark = useMemo(() => {
    if (theme === 'dark') return true
    if (theme === 'light') return false
    if (typeof window !== 'undefined') {
      return document.documentElement.classList.contains('dark')
    }
    return false
  }, [theme])

  const sigmaSettings = useMemo(() => createSigmaSettings(isDark), [isDark])

  // Theme-switch overlay
  useEffect(() => {
    const changed = prevTheme.current && prevTheme.current !== theme
    prevTheme.current = theme
    if (!changed) return

    setIsThemeSwitching(true)
    const t = setTimeout(() => setIsThemeSwitching(false), 200)
    return () => clearTimeout(t)
  }, [theme])

  // Fetch graph data from API
  useEffect(() => {
    const { setIsFetching, setSigmaGraph, setIsEmpty } = useGraphStore.getState()

    async function load() {
      setIsFetching(true)
      try {
        const [nodesRes, edgesRes] = await Promise.all([
          graphApi.listNodes({ page_size: 100 }),
          graphApi.listEdges({ page_size: 200 }),
        ])
        const nodes = nodesRes.data.data
        const edges = edgesRes.data.data

        if (nodes.length === 0) {
          setIsEmpty(true)
          setSigmaGraph(null)
        } else {
          setIsEmpty(false)
          setSigmaGraph(buildGraph(nodes, edges))
        }
      } catch (err: any) {
        // API not yet implemented (501) — show empty state
        const status = err?.response?.status
        if (status === 501 || status === 404) {
          setIsEmpty(true)
        } else {
          console.error('Failed to load graph data:', err)
          setIsEmpty(true)
        }
        setSigmaGraph(null)
      } finally {
        setIsFetching(false)
      }
    }

    load()

    return () => {
      useGraphStore.getState().reset()
    }
  }, [])

  // Cleanup sigma on unmount
  useEffect(() => {
    return () => {
      const instance = useGraphStore.getState().sigmaInstance as any
      if (instance) {
        try { instance.kill() } catch { /* ignore */ }
        useGraphStore.getState().setSigmaInstance(null)
      }
    }
  }, [])

  return (
    <div className="relative h-full w-full overflow-hidden">
      <SigmaContainer
        settings={sigmaSettings}
        className="!size-full"
        style={{ background: isDark ? '#111827' : '#F9FAFB' }}
        ref={sigmaRef}
      >
        <GraphControl />
        {enableNodeDrag && <GraphDragEvents />}
        <FocusOnNode node={autoFocusedNode} move={moveToSelectedNode} />

        {/* Top-left: search */}
        <div className="absolute top-3 left-3 flex items-start gap-2 z-10">
          {showNodeSearchBar && !isThemeSwitching && !isEmpty && <GraphSearch />}
        </div>

        {/* Bottom-left: controls */}
        {!isEmpty && (
          <div className="absolute bottom-3 left-3 flex flex-col gap-0.5 bg-white/80 dark:bg-gray-900/80 backdrop-blur border border-gray-200 dark:border-gray-700 rounded-xl p-1 shadow-sm z-10">
            <LayoutsControl />
            <ZoomControl />
          </div>
        )}

        {/* Top-right: properties panel */}
        {showPropertyPanel && (
          <div className="absolute top-3 right-3 z-10">
            <PropertiesPanel />
          </div>
        )}

        {/* Bottom-right: legend */}
        {showLegend && !isEmpty && (
          <div className="absolute bottom-3 right-3 z-10">
            <Legend />
          </div>
        )}
      </SigmaContainer>

      {/* Empty state overlay */}
      {!isFetching && isEmpty && <EmptyState />}

      {/* Loading / theme-switch overlay */}
      {(isFetching || isThemeSwitching) && (
        <div className="absolute inset-0 flex items-center justify-center bg-white/80 dark:bg-gray-900/80 z-20">
          <div className="text-center">
            <div className="mx-auto mb-2 h-8 w-8 animate-spin rounded-full border-4 border-indigo-600 border-t-transparent" />
            <p className="text-sm text-gray-500">
              {isThemeSwitching ? 'Switching theme…' : 'Loading graph…'}
            </p>
          </div>
        </div>
      )}
    </div>
  )
}
