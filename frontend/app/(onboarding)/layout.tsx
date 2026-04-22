'use client'

import { useAuth } from '@/hooks/useAuth'
import { useRouter, usePathname } from 'next/navigation'
import { useEffect } from 'react'

const STEP_MAP: Record<string, number> = {
  '/onboarding/profile': 1,
  '/onboarding/interests': 2,
  '/onboarding/complete': 3,
}

export default function OnboardingLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const { isLoading, session, isOnboarded } = useAuth()
  const router = useRouter()
  const pathname = usePathname()
  const isAuthenticated = !!session
  const currentStep = STEP_MAP[pathname] ?? 1

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      router.replace('/login')
    } else if (!isLoading && isOnboarded) {
      router.replace('/dashboard')
    }
  }, [isLoading, isAuthenticated, isOnboarded, router])

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-gray-500">Loading...</p>
      </div>
    )
  }

  if (isOnboarded || !isAuthenticated) {
    return null
  }

  return (
    <>
      <div className="flex items-center justify-center py-6">
        <div className="flex items-center gap-2">
          {[1, 2, 3].map((step) => (
            <div key={step} className="flex items-center gap-2">
              <div
                className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-medium ${
                  step <= currentStep
                    ? 'bg-black text-white'
                    : 'bg-gray-200 text-gray-500'
                }`}
              >
                {step}
              </div>
              {step < 3 && (
                <div
                  className={`h-0.5 w-8 ${
                    step < currentStep ? 'bg-black' : 'bg-gray-200'
                  }`}
                />
              )}
            </div>
          ))}
        </div>
      </div>
      {children}
    </>
  )
}
