'use client'

import { useCallback, useEffect, useRef, useState } from 'react'

import { contentApi } from '@/lib/api/client'
import type { ContentFilters, ContentItem, ContentStatus } from '@/lib/types/content'

// Statuses that indicate active pipeline work — trigger polling while any item has one
const IN_PROGRESS_STATUSES = new Set<ContentStatus>([
  'pending',
  'extracting',
  'normalising',
  'summarising',
  'extracting_entities',
  'classifying',
  'embedding',
])

const POLL_INTERVAL_MS = 3_000

interface UseContentListResult {
  items: ContentItem[]
  total: number
  loading: boolean
  error: string | null
  refetch: () => Promise<void>
}

export function useContentList(filters?: ContentFilters): UseContentListResult {
  const [items, setItems] = useState<ContentItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Serialize filters to a stable string so useCallback only re-creates when
  // filter values actually change (avoids infinite refetch on object identity change)
  const filtersKey = JSON.stringify(filters ?? {})

  const refetch = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await contentApi.list(filters)
      setItems(res.data.data)
      setTotal(res.data.total)
    } catch {
      setError('Failed to load saves')
    } finally {
      setLoading(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filtersKey])

  useEffect(() => {
    refetch()
  }, [refetch])

  // Poll every 3s while any item is still being processed.
  // The interval is cleared as soon as all items reach a terminal state
  // (processed or failed), so there's no unnecessary background traffic.
  const refetchRef = useRef(refetch)
  refetchRef.current = refetch

  useEffect(() => {
    const hasInProgress = items.some(i => IN_PROGRESS_STATUSES.has(i.status))
    if (!hasInProgress) return

    const id = setInterval(() => {
      refetchRef.current()
    }, POLL_INTERVAL_MS)

    return () => clearInterval(id)
  }, [items])

  return { items, total, loading, error, refetch }
}
