'use client'

import Link from 'next/link'

import { useContentList } from '@/hooks/useContentList'
import { useAuth } from '@/hooks/useAuth'

function StatCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded border border-gray-200 bg-white p-4">
      <p className="text-sm text-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-bold">{value}</p>
    </div>
  )
}

export default function DashboardPage() {
  const { user } = useAuth()
  const displayName = user?.user_metadata?.display_name ?? user?.email?.split('@')[0] ?? 'there'

  // Fetch the 5 most recent saves; total gives us the stat card count
  const { items: recentItems, total, loading: savesLoading } = useContentList({ page: 1, page_size: 5 })

  return (
    <div className="p-6 space-y-8">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold">Welcome back, {displayName}</h1>
        <p className="mt-1 text-sm text-gray-500">Your second brain is ready.</p>
      </div>

      {/* Quick Stats */}
      <section>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">Overview</h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <StatCard label="Total Saves" value={savesLoading ? '—' : total} />
          <StatCard label="Connections" value="—" />
          <StatCard label="Conversations" value="—" />
          <StatCard label="Pending Actions" value="—" />
        </div>
      </section>

      {/* Recent Saves */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-gray-500">Recent Saves</h2>
          <Link href="/saves" className="text-xs text-gray-500 hover:text-black underline">
            View all →
          </Link>
        </div>
        {savesLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="h-14 animate-pulse rounded border border-gray-200 bg-gray-100" />
            ))}
          </div>
        ) : recentItems.length === 0 ? (
          <div className="rounded border border-dashed border-gray-300 bg-white p-6 text-center">
            <p className="text-sm text-gray-500">No items saved yet.</p>
            <p className="mt-1 text-xs text-gray-400">Save your first link to get started — AI will process and connect it automatically.</p>
            <Link
              href="/saves"
              className="mt-4 inline-block rounded bg-black px-4 py-2 text-sm text-white hover:bg-gray-800 transition-colors"
            >
              Add a save
            </Link>
          </div>
        ) : (
          <div className="space-y-2">
            {recentItems.map((item) => (
              <div key={item.id} className="flex items-center justify-between rounded border border-gray-200 bg-white px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {item.title ?? item.url ?? 'Untitled'}
                  </p>
                  <p className="text-xs text-gray-400">{new Date(item.created_at).toLocaleDateString()}</p>
                </div>
                <span className={`ml-3 shrink-0 rounded px-2 py-0.5 text-xs font-medium ${
                  item.status === 'processed' ? 'bg-green-100 text-green-800' :
                  item.status === 'failed' ? 'bg-red-100 text-red-800' :
                  item.status === 'pending' ? 'bg-yellow-100 text-yellow-800' :
                  'bg-blue-100 text-blue-800'
                }`}>
                  {item.status}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Knowledge Graph Preview */}
      <section>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">Knowledge Graph</h2>
        <div className="flex items-center justify-between rounded border border-dashed border-gray-300 bg-white p-6">
          <div>
            <p className="text-sm font-medium">Your knowledge graph will appear here.</p>
            <p className="mt-1 text-xs text-gray-500">
              Save a few items and the AI will automatically connect them into a graph of ideas.
            </p>
          </div>
          <Link
            href="/graph"
            className="ml-4 shrink-0 rounded bg-black px-4 py-2 text-sm text-white hover:bg-gray-800 transition-colors"
          >
            Open graph
          </Link>
        </div>
      </section>

      {/* Action Suggestions */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-gray-500">Action Suggestions</h2>
          <Link href="/actions" className="text-xs text-gray-500 hover:text-black underline">
            View all →
          </Link>
        </div>
        <div className="rounded border border-dashed border-gray-300 bg-white p-6 text-center">
          <p className="text-sm text-gray-500">No action suggestions yet.</p>
          <p className="mt-1 text-xs text-gray-400">
            Chat with your second brain to generate concrete next steps from your saved content.
          </p>
          <Link
            href="/chat"
            className="mt-4 inline-block rounded bg-black px-4 py-2 text-sm text-white hover:bg-gray-800 transition-colors"
          >
            Start a chat
          </Link>
        </div>
      </section>
    </div>
  )
}
