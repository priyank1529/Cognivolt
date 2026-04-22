'use client'

import { useSigma } from '@react-sigma/core'
import { ZoomIn, ZoomOut, Maximize2 } from 'lucide-react'

export default function ZoomControl() {
  const sigma = useSigma()

  const zoomIn = () => sigma.getCamera().animatedZoom({ factor: 1.5, duration: 200 })
  const zoomOut = () => sigma.getCamera().animatedUnzoom({ factor: 1.5, duration: 200 })

  const reset = () => {
    try {
      const graph = sigma.getGraph()
      if (graph.order === 0) {
        sigma.getCamera().animatedReset({ duration: 300 })
        return
      }
      sigma.setCustomBBox(null)
      sigma.getCamera().animatedReset({ duration: 300 })
    } catch {
      sigma.getCamera().animatedReset({ duration: 300 })
    }
  }

  return (
    <>
      <button
        onClick={zoomIn}
        title="Zoom in"
        className="flex items-center justify-center w-9 h-9 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-600 dark:text-gray-300 transition-colors"
      >
        <ZoomIn className="w-4 h-4" />
      </button>
      <button
        onClick={zoomOut}
        title="Zoom out"
        className="flex items-center justify-center w-9 h-9 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-600 dark:text-gray-300 transition-colors"
      >
        <ZoomOut className="w-4 h-4" />
      </button>
      <button
        onClick={reset}
        title="Reset view"
        className="flex items-center justify-center w-9 h-9 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 text-gray-600 dark:text-gray-300 transition-colors"
      >
        <Maximize2 className="w-4 h-4" />
      </button>
    </>
  )
}
