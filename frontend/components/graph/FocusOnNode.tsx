'use client'

import { useEffect } from 'react'
import { useSigma } from '@react-sigma/core'
import { animateNodes } from 'sigma/utils'

interface Props {
  node: string | null
  move?: boolean
}

export default function FocusOnNode({ node, move }: Props) {
  const sigma = useSigma()

  useEffect(() => {
    if (!node || !sigma) return

    const graph = sigma.getGraph()
    if (!graph.hasNode(node)) return

    if (move) {
      const nodePosition = sigma.getNodeDisplayData(node)
      if (nodePosition) {
        sigma.getCamera().animate(
          { x: nodePosition.x, y: nodePosition.y, ratio: 0.5 },
          { duration: 400 }
        )
      }
    }
  }, [node, move, sigma])

  return null
}
