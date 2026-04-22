'use client'

import { useEffect } from 'react'
import { useRegisterEvents, useSetSettings, useSigma } from '@react-sigma/core'
import { useLayoutForceAtlas2 } from '@react-sigma/layout-forceatlas2'
import { useGraphStore, type NodeAttributes, type EdgeAttributes } from '@/stores/graph'
import { useGraphSettings } from '@/stores/graphSettings'
import {
  labelColorDark,
  labelColorLight,
  labelColorHighlightedDark,
  nodeColorDisabled,
  nodeBorderColorSelected,
  edgeColorDark,
  edgeColorSelected,
  edgeColorHighlightedDark,
  edgeColorHighlightedLight,
  EDGE_TYPE_COLORS,
} from '@/lib/graphConstants'

function isDark(): boolean {
  return document.documentElement.classList.contains('dark')
}

export default function GraphControl() {
  const sigma = useSigma<NodeAttributes, EdgeAttributes>()
  const registerEvents = useRegisterEvents<NodeAttributes, EdgeAttributes>()
  const setSettings = useSetSettings<NodeAttributes, EdgeAttributes>()

  const maxIterations = useGraphSettings((s) => s.graphLayoutMaxIterations)
  const { assign: assignLayout } = useLayoutForceAtlas2({ iterations: maxIterations })

  const hideUnselected = useGraphSettings((s) => s.enableHideUnselectedEdges)
  const enableEdgeEvents = useGraphSettings((s) => s.enableEdgeEvents)
  const renderEdgeLabels = useGraphSettings((s) => s.showEdgeLabel)
  const renderLabels = useGraphSettings((s) => s.showNodeLabel)

  const selectedNode = useGraphStore((s) => s.selectedNode)
  const focusedNode = useGraphStore((s) => s.focusedNode)
  const selectedEdge = useGraphStore((s) => s.selectedEdge)
  const focusedEdge = useGraphStore((s) => s.focusedEdge)
  const sigmaGraph = useGraphStore((s) => s.sigmaGraph)

  // Bind the graphology graph to sigma and run initial layout
  useEffect(() => {
    if (!sigmaGraph || !sigma) return
    try {
      if (typeof (sigma as any).setGraph === 'function') {
        ;(sigma as any).setGraph(sigmaGraph)
      }
      assignLayout()
    } catch (e) {
      console.error('Error binding graph to sigma:', e)
    }
  }, [sigma, sigmaGraph, assignLayout])

  // Store the sigma instance
  useEffect(() => {
    if (sigma && !useGraphStore.getState().sigmaInstance) {
      useGraphStore.getState().setSigmaInstance(sigma)
    }
  }, [sigma])

  // Register mouse / click events
  useEffect(() => {
    const { setFocusedNode, setSelectedNode, setFocusedEdge, setSelectedEdge, clearSelection } =
      useGraphStore.getState()

    const events: Record<string, (e: any) => void> = {
      enterNode: ({ node }: { node: string }) => {
        if (sigma.getGraph().hasNode(node)) setFocusedNode(node)
      },
      leaveNode: () => setFocusedNode(null),
      clickNode: ({ node }: { node: string }) => {
        if (sigma.getGraph().hasNode(node)) {
          setSelectedNode(node)
          setSelectedEdge(null)
        }
      },
      clickStage: () => clearSelection(),
    }

    if (enableEdgeEvents) {
      events.clickEdge = ({ edge }: { edge: string }) => {
        setSelectedEdge(edge)
        setSelectedNode(null)
      }
      events.enterEdge = ({ edge }: { edge: string }) => setFocusedEdge(edge)
      events.leaveEdge = () => setFocusedEdge(null)
    }

    registerEvents(events)
  }, [registerEvents, enableEdgeEvents, sigma])

  // Apply node + edge reducers & display settings
  useEffect(() => {
    const dark = isDark()
    const labelColor = dark ? labelColorDark : labelColorLight
    const edgeColor = dark ? edgeColorDark : undefined

    setSettings({
      enableEdgeEvents,
      renderEdgeLabels,
      renderLabels,

      nodeReducer: (node, data) => {
        const graph = sigma.getGraph()
        if (!graph.hasNode(node)) return { ...data, highlighted: false, labelColor }

        const newData: NodeAttributes & { labelColor?: string; borderColor?: string } = {
          ...data,
          highlighted: false,
          labelColor,
        }

        const activeNode = focusedNode ?? selectedNode
        const activeEdge = focusedEdge ?? selectedEdge

        if (activeNode && graph.hasNode(activeNode)) {
          if (node === activeNode || graph.neighbors(activeNode).includes(node)) {
            newData.highlighted = true
            if (node === selectedNode) newData.borderColor = nodeBorderColorSelected
            if (dark) newData.labelColor = labelColorHighlightedDark
          } else {
            newData.color = nodeColorDisabled
          }
        } else if (activeEdge && graph.hasEdge(activeEdge)) {
          if (graph.extremities(activeEdge).includes(node)) {
            newData.highlighted = true
          } else {
            newData.color = nodeColorDisabled
          }
        }

        return newData
      },

      edgeReducer: (edge, data) => {
        const graph = sigma.getGraph()
        if (!graph.hasEdge(edge)) return { ...data, hidden: false, color: edgeColor }

        // Use the edge's own type colour as base
        const edgeType = graph.getEdgeAttribute(edge, 'edgeType') as string | undefined
        const typeColor = edgeType ? EDGE_TYPE_COLORS[edgeType] : undefined
        const newData = { ...data, hidden: false, color: typeColor ?? edgeColor }

        const activeNode = focusedNode ?? selectedNode
        const highlightColor = dark ? edgeColorHighlightedDark : edgeColorHighlightedLight

        if (activeNode && graph.hasNode(activeNode)) {
          if (hideUnselected && !graph.extremities(edge).includes(activeNode)) {
            newData.hidden = true
          } else if (graph.extremities(edge).includes(activeNode)) {
            newData.color = highlightColor
          }
        } else {
          const activeEdge = selectedEdge ?? focusedEdge
          if (activeEdge) {
            if (edge === selectedEdge) newData.color = edgeColorSelected
            else if (edge === focusedEdge) newData.color = highlightColor
            else if (hideUnselected) newData.hidden = true
          }
        }

        return newData
      },
    })
  }, [
    selectedNode,
    focusedNode,
    selectedEdge,
    focusedEdge,
    setSettings,
    sigma,
    hideUnselected,
    enableEdgeEvents,
    renderEdgeLabels,
    renderLabels,
  ])

  return null
}
