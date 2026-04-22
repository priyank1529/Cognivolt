'use client'

import { useState } from 'react'
import { LoginForm } from '@/components/auth/LoginForm'
import { OAuthButtons } from '@/components/auth/OAuthButtons'
import { MagicLinkForm } from '@/components/auth/MagicLinkForm'
import Link from 'next/link'

type Tab = 'password' | 'magic'

export default function LoginPage() {
  const [tab, setTab] = useState<Tab>('password')

  return (
    <main className="flex min-h-screen items-center justify-center bg-gray-50">
      <div className="w-full max-w-md rounded-lg bg-white p-8 shadow">
        <h1 className="mb-6 text-2xl font-bold">Sign in to CogniVault</h1>

        <div className="mb-6 flex gap-4 border-b">
          <button
            onClick={() => setTab('password')}
            className={`pb-2 text-sm font-medium ${tab === 'password' ? 'border-b-2 border-black' : 'text-gray-500'}`}
          >
            Email & Password
          </button>
          <button
            onClick={() => setTab('magic')}
            className={`pb-2 text-sm font-medium ${tab === 'magic' ? 'border-b-2 border-black' : 'text-gray-500'}`}
          >
            Magic Link
          </button>
        </div>

        {tab === 'password' ? (
          <>
            <OAuthButtons />
            <div className="my-4 flex items-center gap-2">
              <div className="flex-1 border-t" />
              <span className="text-xs text-gray-400">or</span>
              <div className="flex-1 border-t" />
            </div>
            <LoginForm />
          </>
        ) : (
          <MagicLinkForm />
        )}

        <p className="mt-4 text-center text-sm text-gray-500">
          Don&apos;t have an account?{' '}
          <Link href="/signup" className="font-medium text-black underline">
            Sign up
          </Link>
        </p>
      </div>
    </main>
  )
}
