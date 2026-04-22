'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'

import { adminApi } from '@/lib/api/client'
import type { AdminUser } from '@/lib/types/admin'

export default function AdminPage() {
  const router = useRouter()
  const [checking, setChecking] = useState(true)
  const [users, setUsers] = useState<AdminUser[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loadingUsers, setLoadingUsers] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [suspendingId, setSuspendingId] = useState<string | null>(null)

  const PAGE_SIZE = 20
  const totalPages = Math.ceil(total / PAGE_SIZE)

  // Gate: redirect non-admins to dashboard
  useEffect(() => {
    adminApi.check()
      .then(({ data }) => {
        if (!data.is_admin) router.replace('/dashboard')
        else setChecking(false)
      })
      .catch(() => router.replace('/dashboard'))
  }, [router])

  // Load user list whenever page changes
  useEffect(() => {
    if (checking) return
    setLoadingUsers(true)
    setError(null)
    adminApi.listUsers(page, PAGE_SIZE)
      .then(({ data }) => {
        setUsers(data.data)
        setTotal(data.total)
      })
      .catch(() => setError('Failed to load users.'))
      .finally(() => setLoadingUsers(false))
  }, [checking, page])

  const handleSuspend = async (userId: string) => {
    if (!confirm('Suspend this user?')) return
    setSuspendingId(userId)
    try {
      await adminApi.suspendUser(userId)
      // Refetch current page to reflect updated state
      const { data } = await adminApi.listUsers(page, PAGE_SIZE)
      setUsers(data.data)
      setTotal(data.total)
    } catch {
      setError('Failed to suspend user.')
    } finally {
      setSuspendingId(null)
    }
  }

  if (checking) {
    return (
      <div className="flex h-64 items-center justify-center">
        <p className="text-sm text-gray-500">Checking access…</p>
      </div>
    )
  }

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Admin</h1>
        <p className="mt-1 text-sm text-gray-500">Manage users</p>
      </div>

      {error && (
        <p className="rounded bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">{error}</p>
      )}

      {loadingUsers ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-12 animate-pulse rounded border border-gray-200 bg-gray-100" />
          ))}
        </div>
      ) : (
        <div className="overflow-x-auto rounded border border-gray-200 bg-white">
          <table className="w-full text-sm">
            <thead className="border-b border-gray-200 bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left font-medium text-gray-600">Email</th>
                <th className="px-4 py-3 text-left font-medium text-gray-600">Name</th>
                <th className="px-4 py-3 text-left font-medium text-gray-600">Tier</th>
                <th className="px-4 py-3 text-left font-medium text-gray-600">Joined</th>
                <th className="px-4 py-3 text-left font-medium text-gray-600">Status</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {users.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-gray-400">
                    No users found.
                  </td>
                </tr>
              ) : (
                users.map((u) => (
                  <tr key={u.user_id}>
                    <td className="px-4 py-3">{u.email}</td>
                    <td className="px-4 py-3 text-gray-600">{u.display_name ?? '—'}</td>
                    <td className="px-4 py-3">
                      <span className={`rounded px-2 py-0.5 text-xs font-medium ${
                        u.plan === 'pro' ? 'bg-purple-100 text-purple-800' : 'bg-gray-100 text-gray-700'
                      }`}>
                        {u.plan}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-gray-500">
                      {new Date(u.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-4 py-3">
                      <span className="text-xs text-green-600">Active</span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={() => handleSuspend(u.user_id)}
                        disabled={suspendingId === u.user_id}
                        className="text-xs text-red-500 hover:underline disabled:opacity-50"
                      >
                        {suspendingId === u.user_id ? 'Suspending…' : 'Suspend'}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-3">
          <button
            onClick={() => setPage((p) => p - 1)}
            disabled={page === 1}
            className="rounded border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            Previous
          </button>
          <span className="text-sm text-gray-500">{page} / {totalPages}</span>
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
