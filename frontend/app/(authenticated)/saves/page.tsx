'use client'

import { useRef, useState } from 'react'

import { contentApi } from '@/lib/api/client'
import { useContentList } from '@/hooks/useContentList'
import type { ActionType, ContentFilters, ContentItem, ContentStatus } from '@/lib/types/content'

// ─── Status badge ────────────────────────────────────────────────────────────

const STATUS_STYLES: Record<ContentStatus, string> = {
  pending: 'bg-yellow-100 text-yellow-800',
  extracting: 'bg-blue-100 text-blue-800',
  normalising: 'bg-blue-100 text-blue-800',
  summarising: 'bg-blue-100 text-blue-800',
  extracting_entities: 'bg-blue-100 text-blue-800',
  classifying: 'bg-blue-100 text-blue-800',
  embedding: 'bg-blue-100 text-blue-800',
  processed: 'bg-green-100 text-green-800',
  failed: 'bg-red-100 text-red-800',
}

function StatusBadge({ status }: { status: ContentStatus }) {
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[status]}`}>
      {status}
    </span>
  )
}

// ─── Single content card ─────────────────────────────────────────────────────

interface ContentCardProps {
  item: ContentItem
  onDeleted: (id: string) => void
  onUpdated: (updated: ContentItem) => void
}

function ContentCard({ item, onDeleted, onUpdated }: ContentCardProps) {
  const [editingNote, setEditingNote] = useState(false)
  const [noteValue, setNoteValue] = useState(item.user_note ?? '')
  const [saving, setSaving] = useState(false)
  const [retrying, setRetrying] = useState(false)
  const [deleting, setDeleting] = useState(false)

  const handleSaveNote = async () => {
    setSaving(true)
    try {
      const res = await contentApi.update(item.id, { user_note: noteValue })
      onUpdated(res.data.data)
      setEditingNote(false)
    } finally {
      setSaving(false)
    }
  }

  const handleRetry = async () => {
    setRetrying(true)
    try {
      await contentApi.retry(item.id)
      onUpdated({ ...item, status: 'pending' })
    } finally {
      setRetrying(false)
    }
  }

  const handleDelete = async () => {
    if (!confirm('Delete this item?')) return
    setDeleting(true)
    try {
      await contentApi.delete(item.id)
      onDeleted(item.id)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="rounded border border-gray-200 bg-white p-4 space-y-2">
      {/* Header row */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">
            {item.title ?? item.url ?? 'Untitled'}
          </p>
          {item.url && (
            <a
              href={item.url}
              target="_blank"
              rel="noopener noreferrer"
              className="truncate text-xs text-gray-400 hover:underline"
            >
              {item.url}
            </a>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <StatusBadge status={item.status} />
          {item.action_type && (
            <span className="rounded bg-gray-100 px-2 py-0.5 text-xs text-gray-600">
              {item.action_type}
            </span>
          )}
        </div>
      </div>

      {/* Summary */}
      {item.summary && (
        <p className="line-clamp-2 text-xs text-gray-600">{item.summary}</p>
      )}

      {/* Note section */}
      {editingNote ? (
        <div className="space-y-1">
          <textarea
            value={noteValue}
            onChange={(e) => setNoteValue(e.target.value)}
            rows={2}
            className="w-full rounded border px-2 py-1 text-xs"
            placeholder="Add a note..."
          />
          <div className="flex gap-2">
            <button
              onClick={handleSaveNote}
              disabled={saving}
              className="rounded bg-black px-2 py-1 text-xs text-white disabled:opacity-50"
            >
              {saving ? 'Saving…' : 'Save note'}
            </button>
            <button
              onClick={() => { setEditingNote(false); setNoteValue(item.user_note ?? '') }}
              className="rounded border px-2 py-1 text-xs"
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        item.user_note && (
          <p className="text-xs text-gray-500 italic">&ldquo;{item.user_note}&rdquo;</p>
        )
      )}

      {/* Footer actions */}
      <div className="flex items-center justify-between pt-1">
        <span className="text-xs text-gray-400">
          {new Date(item.created_at).toLocaleDateString()}
        </span>
        <div className="flex gap-2">
          {item.status === 'failed' && (
            <button
              onClick={handleRetry}
              disabled={retrying}
              className="text-xs text-blue-600 hover:underline disabled:opacity-50"
            >
              {retrying ? 'Retrying…' : 'Retry'}
            </button>
          )}
          <button
            onClick={() => setEditingNote(true)}
            className="text-xs text-gray-500 hover:underline"
          >
            {item.user_note ? 'Edit note' : 'Add note'}
          </button>
          <button
            onClick={handleDelete}
            disabled={deleting}
            className="text-xs text-red-500 hover:underline disabled:opacity-50"
          >
            {deleting ? 'Deleting…' : 'Delete'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Main page ────────────────────────────────────────────────────────────────

const PAGE_SIZE = 20

export default function SavesPage() {
  // Ingestion state
  const [activeTab, setActiveTab] = useState<'url' | 'file'>('url')
  const [urlInput, setUrlInput] = useState('')
  const [urlNote, setUrlNote] = useState('')
  const [fileNote, setFileNote] = useState('')
  const [ingesting, setIngesting] = useState(false)
  const [ingestError, setIngestError] = useState<string | null>(null)
  const [ingestSuccess, setIngestSuccess] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Filter + pagination state
  const [statusFilter, setStatusFilter] = useState<ContentStatus | ''>('')
  const [actionFilter, setActionFilter] = useState<ActionType | ''>('')
  const [page, setPage] = useState(1)

  const filters: ContentFilters = {
    page,
    page_size: PAGE_SIZE,
    ...(statusFilter ? { status: statusFilter } : {}),
    ...(actionFilter ? { action_type: actionFilter } : {}),
  }

  const { items, total, loading, error, refetch } = useContentList(filters)
  const totalPages = Math.ceil(total / PAGE_SIZE)

  // Optimistically prepend a new item after successful ingestion
  const handleIngestSuccess = (newItem: ContentItem, successMsg: string) => {
    setIngestSuccess(successMsg)
    setIngestError(null)
    refetch()
  }

  const handleUrlSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!urlInput.trim()) return
    setIngesting(true)
    setIngestError(null)
    setIngestSuccess(null)
    try {
      const res = await contentApi.create({ url: urlInput.trim(), user_note: urlNote || undefined })
      setUrlInput('')
      setUrlNote('')
      handleIngestSuccess(res.data.data, 'URL saved — AI is processing it.')
    } catch {
      setIngestError('Failed to save URL. Please try again.')
    } finally {
      setIngesting(false)
    }
  }

  const handleFileSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const file = fileInputRef.current?.files?.[0]
    if (!file) return
    setIngesting(true)
    setIngestError(null)
    setIngestSuccess(null)
    try {
      const res = await contentApi.upload(file, fileNote || undefined)
      if (fileInputRef.current) fileInputRef.current.value = ''
      setFileNote('')
      handleIngestSuccess(res.data.data, `"${file.name}" uploaded — AI is processing it.`)
    } catch {
      setIngestError('Failed to upload file. Please try again.')
    } finally {
      setIngesting(false)
    }
  }

  const handleItemDeleted = (id: string) => {
    refetch()
    // Reset to page 1 if we're on a later page and it might now be empty
    if (page > 1 && items.length === 1) setPage((p) => p - 1)
  }

  const handleItemUpdated = (updated: ContentItem) => {
    refetch()
  }

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Saves</h1>

      {/* ── Ingestion card ── */}
      <section className="rounded border border-gray-200 bg-white">
        {/* Tabs */}
        <div className="flex border-b border-gray-200">
          <button
            onClick={() => setActiveTab('url')}
            className={`px-5 py-3 text-sm font-medium transition-colors ${
              activeTab === 'url'
                ? 'border-b-2 border-black text-black'
                : 'text-gray-500 hover:text-black'
            }`}
          >
            Add URL
          </button>
          <button
            onClick={() => setActiveTab('file')}
            className={`px-5 py-3 text-sm font-medium transition-colors ${
              activeTab === 'file'
                ? 'border-b-2 border-black text-black'
                : 'text-gray-500 hover:text-black'
            }`}
          >
            Upload File
          </button>
        </div>

        <div className="p-5">
          {/* Feedback messages */}
          {ingestSuccess && (
            <p className="mb-3 rounded bg-green-50 px-3 py-2 text-sm text-green-700">
              {ingestSuccess}
            </p>
          )}
          {ingestError && (
            <p className="mb-3 rounded bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">
              {ingestError}
            </p>
          )}

          {activeTab === 'url' ? (
            <form onSubmit={handleUrlSubmit} className="space-y-3">
              <div>
                <label htmlFor="url-input" className="block text-sm font-medium">
                  URL
                </label>
                <input
                  id="url-input"
                  type="url"
                  value={urlInput}
                  onChange={(e) => setUrlInput(e.target.value)}
                  placeholder="https://example.com/article"
                  required
                  className="mt-1 w-full rounded border px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-black"
                />
              </div>
              <div>
                <div className="flex items-baseline justify-between">
                  <label htmlFor="url-note" className="block text-sm font-medium">
                    Note <span className="text-gray-400 font-normal">(optional)</span>
                  </label>
                  <span className={`text-xs ${urlNote.length > 500 ? 'text-red-500' : 'text-gray-400'}`}>
                    {urlNote.length}/500
                  </span>
                </div>
                <textarea
                  id="url-note"
                  value={urlNote}
                  onChange={(e) => setUrlNote(e.target.value)}
                  rows={2}
                  placeholder="Why are you saving this?"
                  className="mt-1 w-full rounded border px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-black"
                />
              </div>
              <button
                type="submit"
                disabled={ingesting || !urlInput.trim() || urlNote.length > 500}
                className="rounded bg-black px-4 py-2 text-sm text-white hover:bg-gray-800 transition-colors disabled:opacity-50"
              >
                {ingesting ? 'Saving…' : 'Save'}
              </button>
            </form>
          ) : (
            <form onSubmit={handleFileSubmit} className="space-y-3">
              <div>
                <label htmlFor="file-input" className="block text-sm font-medium">
                  File <span className="text-gray-400 font-normal">(PDF, TXT, DOCX)</span>
                </label>
                <input
                  id="file-input"
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.txt,.docx,application/pdf,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                  required
                  className="mt-1 block w-full text-sm"
                />
              </div>
              <div>
                <div className="flex items-baseline justify-between">
                  <label htmlFor="file-note" className="block text-sm font-medium">
                    Note <span className="text-gray-400 font-normal">(optional)</span>
                  </label>
                  <span className={`text-xs ${fileNote.length > 500 ? 'text-red-500' : 'text-gray-400'}`}>
                    {fileNote.length}/500
                  </span>
                </div>
                <textarea
                  id="file-note"
                  value={fileNote}
                  onChange={(e) => setFileNote(e.target.value)}
                  rows={2}
                  placeholder="What is this file about?"
                  className="mt-1 w-full rounded border px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-black"
                />
              </div>
              <button
                type="submit"
                disabled={ingesting || fileNote.length > 500}
                className="rounded bg-black px-4 py-2 text-sm text-white hover:bg-gray-800 transition-colors disabled:opacity-50"
              >
                {ingesting ? 'Uploading…' : 'Upload'}
              </button>
            </form>
          )}
        </div>
      </section>

      {/* ── Filter bar ── */}
      <section className="flex flex-wrap gap-3 items-center">
        <select
          value={statusFilter}
          onChange={(e) => { setStatusFilter(e.target.value as ContentStatus | ''); setPage(1) }}
          className="rounded border px-3 py-1.5 text-sm"
        >
          <option value="">All statuses</option>
          <option value="pending">Pending</option>
          <option value="processing">Processing</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
        </select>

        <select
          value={actionFilter}
          onChange={(e) => { setActionFilter(e.target.value as ActionType | ''); setPage(1) }}
          className="rounded border px-3 py-1.5 text-sm"
        >
          <option value="">All types</option>
          <option value="READ">Read</option>
          <option value="EXPERIMENT">Experiment</option>
          <option value="IMPLEMENT">Implement</option>
          <option value="SHARE">Share</option>
        </select>

        {total > 0 && (
          <span className="ml-auto text-xs text-gray-500">{total} item{total !== 1 ? 's' : ''}</span>
        )}
      </section>

      {/* ── List ── */}
      <section className="space-y-3">
        {loading ? (
          // Loading skeleton
          Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-24 animate-pulse rounded border border-gray-200 bg-gray-100" />
          ))
        ) : error ? (
          <div className="rounded border border-dashed border-gray-300 bg-white p-6 text-center">
            <p className="text-sm text-red-600">{error}</p>
            <button onClick={refetch} className="mt-2 text-xs text-gray-500 hover:underline">
              Try again
            </button>
          </div>
        ) : items.length === 0 ? (
          <div className="rounded border border-dashed border-gray-300 bg-white p-6 text-center">
            <p className="text-sm text-gray-500">No saves yet — add a URL or upload a file above.</p>
          </div>
        ) : (
          items.map((item) => (
            <ContentCard
              key={item.id}
              item={item}
              onDeleted={handleItemDeleted}
              onUpdated={handleItemUpdated}
            />
          ))
        )}
      </section>

      {/* ── Pagination ── */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-3">
          <button
            onClick={() => setPage((p) => p - 1)}
            disabled={page === 1}
            className="rounded border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            Previous
          </button>
          <span className="text-sm text-gray-500">
            {page} / {totalPages}
          </span>
          <button
            onClick={() => setPage((p) => p + 1)}
            disabled={page >= totalPages}
            className="rounded border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            Next
          </button>
        </div>
      )}
    </div>
  )
}
