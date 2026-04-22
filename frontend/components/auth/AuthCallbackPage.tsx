'use client'

import { useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { getBrowserClient } from '@/lib/supabase/client'
import { usersApi } from '@/lib/api/client'

export function AuthCallbackPage() {
  const router = useRouter()

  useEffect(() => {
    const handleCallback = async () => {
      const supabase = getBrowserClient()

      const { data: { session }, error } = await supabase.auth.exchangeCodeForSession(
        new URL(window.location.href).searchParams.get('code') ?? ''
      )

      if (error || !session) {
        router.replace('/login?error=auth_callback_failed')
        return
      }

      // If onboarded, create user profile; if not, let them complete onboarding
      const isOnboarded = session.user.user_metadata?.onboarded === true
      if (!isOnboarded) {
        try {
          // Try to create the user profile in our backend
          await usersApi.createMe()
        } catch {
          // Non-critical — user may already exist
        }
        router.replace('/onboarding/profile')
      } else {
        router.replace('/dashboard')
      }
    }

    handleCallback()
  }, [router])

  return (
    <div className="flex min-h-screen items-center justify-center">
      <p className="text-gray-500">Signing you in...</p>
    </div>
  )
}
