'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'

import Sidebar from '@/components/navigation/Sidebar'
import { useAuth } from '@/hooks/useAuth'

export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  const { isLoading, session, isOnboarded } = useAuth()
  const router = useRouter()
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    if (!isLoading && !session) {
      router.replace('/login')
    } else if (!isLoading && !isOnboarded) {
      router.replace('/onboarding/profile')
    }
  }, [isLoading, session, isOnboarded, router])

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-gray-500">Loading...</p>
      </div>
    )
  }

  if (!session) return null

  return (
    <div className="flex min-h-screen bg-gray-50">
      <Sidebar mobileOpen={mobileOpen} onMobileClose={() => setMobileOpen(false)} />

      <div className="flex flex-1 flex-col md:ml-64">
        {/* Mobile top bar */}
        <header className="flex h-16 items-center border-b border-gray-200 bg-white px-4 md:hidden">
          <button
            onClick={() => setMobileOpen(true)}
            className="rounded p-2 text-gray-700 hover:bg-gray-100"
            aria-label="Open navigation"
          >
            <svg xmlns="http://www.w3.org/2000/svg" className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          </button>
          <span className="ml-3 font-bold">CogniVault</span>
        </header>

        <main className="flex-1 overflow-y-auto">
          {children}
        </main>
      </div>
    </div>
  )
}
