'use client'

import { useEffect, useRef, useState } from 'react'
import { useAuth } from '@/hooks/useAuth'
import { useRouter } from 'next/navigation'
import { getBrowserClient } from '@/lib/supabase/client'
import { avatarApi, usersApi } from '@/lib/api/client'

const MAX_AVATAR_SIZE_MB = 5
const MAX_AVATAR_SIZE_BYTES = MAX_AVATAR_SIZE_MB * 1024 * 1024

export default function AccountSettingsPage() {
  const { session } = useAuth()
  const router = useRouter()
  const [email, setEmail] = useState<string | null>(null)
  const [providers, setProviders] = useState<string[]>([])

  // Display name state (maps to backend field: display_name)
  const [displayName, setDisplayName] = useState('')
  const [nameLoading, setNameLoading] = useState(false)
  const [nameSuccess, setNameSuccess] = useState<string | null>(null)
  const [nameError, setNameError] = useState<string | null>(null)

  // Avatar state
  const [avatarUrl, setAvatarUrl] = useState<string | null>(null)
  const [avatarError, setAvatarError] = useState<string | null>(null)
  const [avatarSuccess, setAvatarSuccess] = useState<string | null>(null)

  const [isDeleting, setIsDeleting] = useState(false)
  const [deleteInput, setDeleteInput] = useState('')
  const fileInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!session?.user) return
    setEmail(session.user.email ?? null)
    // Load profile (name + avatar_url) and auth providers in parallel
    Promise.all([
      usersApi.getMe().then(({ data }) => {
        setDisplayName(data.data.display_name ?? '')
        setAvatarUrl(data.data.avatar_url ?? null)
      }),
      usersApi.getProviders().then(({ data }) => {
        if (data?.data?.providers) setProviders(data.data.providers as string[])
      }),
    ])
  }, [session])

  const handleSaveName = async () => {
    setNameLoading(true)
    setNameError(null)
    setNameSuccess(null)
    try {
      await usersApi.updateMe({ display_name: displayName })
      setNameSuccess('Display name updated.')
    } catch {
      setNameError('Failed to update name. Please try again.')
    } finally {
      setNameLoading(false)
    }
  }

  const handleAvatarFile = async (file: File) => {
    setAvatarError(null)
    setAvatarSuccess(null)
    if (file.size > MAX_AVATAR_SIZE_BYTES) {
      setAvatarError(`File must be under ${MAX_AVATAR_SIZE_MB}MB`)
      return
    }
    try {
      const formData = new FormData()
      formData.append('file', file)
      const res = await avatarApi.uploadAvatar(formData)
      const newUrl = (res.data as { data?: { avatar_url?: string } }).data?.avatar_url ?? null
      if (newUrl) setAvatarUrl(newUrl)
      setAvatarSuccess('Avatar updated.')
    } catch {
      setAvatarError('Failed to upload avatar. Please try again.')
    }
  }

  const handleDeleteClick = () => setIsDeleting(true)
  const handleDeleteCancel = () => {
    setIsDeleting(false)
    setDeleteInput('')
  }

  const handleDeleteConfirm = async () => {
    if (deleteInput !== 'delete') return
    await usersApi.deleteMe()
    const supabase = getBrowserClient()
    await supabase.auth.signOut()
    router.replace('/login')
  }

  return (
    <main className="p-8">
      <h1 className="mb-6 text-2xl font-bold">Account Settings</h1>

      {/* Email */}
      <section className="mb-8">
        <h2 className="mb-2 text-lg font-medium">Email</h2>
        {email ? (
          <p className="text-gray-700">{email}</p>
        ) : (
          <p className="text-gray-400">Loading...</p>
        )}
      </section>

      {/* Connected providers */}
      <section className="mb-8">
        <h2 className="mb-2 text-lg font-medium">Connected accounts</h2>
        {providers.length > 0 ? (
          <ul className="space-y-1">
            {providers.map((p) => (
              <li key={p} className="text-gray-700">
                {p}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-gray-400">Loading...</p>
        )}
      </section>

      {/* Display name */}
      <section className="mb-8">
        <h2 className="mb-2 text-lg font-medium">Display name</h2>
        <div className="flex items-center gap-3">
          <input
            type="text"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="Your name"
            className="rounded border px-3 py-2 text-sm w-64 focus:outline-none focus:ring-1 focus:ring-black"
          />
          <button
            onClick={handleSaveName}
            disabled={nameLoading}
            className="rounded bg-black px-4 py-2 text-sm text-white hover:bg-gray-800 transition-colors disabled:opacity-50"
          >
            {nameLoading ? 'Saving…' : 'Save'}
          </button>
        </div>
        {nameSuccess && <p className="mt-1 text-sm text-green-600">{nameSuccess}</p>}
        {nameError && <p className="mt-1 text-sm text-red-600" role="alert">{nameError}</p>}
      </section>

      {/* Avatar upload */}
      <section className="mb-8">
        <h2 className="mb-2 text-lg font-medium">Avatar</h2>
        <div className="space-y-3">
          {avatarUrl && (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={avatarUrl}
              alt="Current avatar"
              width={40}
              height={40}
              className="h-10 w-10 rounded-full object-cover"
            />
          )}
          <div>
            <label htmlFor="avatar-upload" className="block text-sm text-gray-600">
              Upload avatar (max {MAX_AVATAR_SIZE_MB}MB)
            </label>
            <input
              id="avatar-upload"
              ref={fileInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) handleAvatarFile(file)
              }}
              className="mt-1 block"
            />
          </div>
          {avatarSuccess && <p className="mt-1 text-sm text-green-600">{avatarSuccess}</p>}
          {avatarError && (
            <p className="mt-1 text-sm text-red-600" role="alert">
              {avatarError}
            </p>
          )}
        </div>
      </section>

      {/* Delete account */}
      <section className="mb-8">
        <h2 className="mb-2 text-lg font-medium text-red-600">Danger zone</h2>
        {!isDeleting ? (
          <button
            onClick={handleDeleteClick}
            className="rounded border border-red-600 px-4 py-2 text-sm text-red-600 hover:bg-red-50"
          >
            Delete account
          </button>
        ) : (
          <div role="dialog" aria-label="Delete account confirmation" className="space-y-3">
            <p className="text-sm text-gray-700">
              This action cannot be undone. All your data will be permanently deleted.
            </p>
            <div>
              <label htmlFor="delete-confirm-input" className="block text-sm">
                Type &quot;delete&quot; to confirm
              </label>
              <input
                id="delete-confirm-input"
                type="text"
                value={deleteInput}
                onChange={(e) => setDeleteInput(e.target.value)}
                className="mt-1 w-full rounded border px-3 py-2"
              />
            </div>
            <div className="flex gap-3">
              <button
                onClick={handleDeleteConfirm}
                disabled={deleteInput !== 'delete'}
                className="rounded bg-red-600 px-4 py-2 text-sm text-white disabled:opacity-50"
              >
                Confirm
              </button>
              <button
                onClick={handleDeleteCancel}
                className="rounded border px-4 py-2 text-sm"
              >
                Cancel
              </button>
            </div>
          </div>
        )}
      </section>
    </main>
  )
}
