'use client'

import { useEffect, useState } from 'react'
import { getBrowserClient } from '@/lib/supabase/client'
import { useRouter } from 'next/navigation'

export function ResetPasswordPage() {
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const router = useRouter()

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const code = params.get('code')

    if (!code) {
      setError('No reset code found. Please request a new password reset link.')
      return
    }

    setLoading(true)
    const supabase = getBrowserClient()
    supabase.auth.exchangeCodeForSession(code).then(({ error }) => {
      setLoading(false)
      if (error) {
        setError(error.message)
      } else {
        router.replace('/settings/account')
      }
    })
  }, [router])

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-gray-500">Setting your new password...</p>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen items-center justify-center">
      <div className="w-full max-w-md p-8">
        <h1 className="mb-6 text-2xl font-bold">Reset Password</h1>
        {error ? (
          <div role="alert" className="text-sm text-red-600">
            {error}
          </div>
        ) : (
          <p className="text-gray-500">Processing your request...</p>
        )}
      </div>
    </div>
  )
}
