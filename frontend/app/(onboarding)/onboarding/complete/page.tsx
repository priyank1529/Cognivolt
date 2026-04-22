'use client'

import { useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { onboardingApi, usersApi } from '@/lib/api/client'

export default function OnboardingCompletePage() {
  const router = useRouter()

  useEffect(() => {
    const complete = async () => {
      await onboardingApi.submitStep('complete', {})
      await usersApi.updateMe({ onboarded: true })
      router.replace('/dashboard')
    }
    complete()
  }, [router])

  return (
    <main className="flex min-h-screen items-center justify-center">
      <div className="w-full max-w-md p-8 text-center">
        <p className="mb-1 text-sm text-gray-500">Step 3 of 3</p>
        <h1 className="mb-4 text-2xl font-bold">You&apos;re all set!</h1>
        <p className="text-gray-500">Setting up your account&hellip;</p>
      </div>
    </main>
  )
}
