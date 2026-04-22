'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import { onboardingApi } from '@/lib/api/client'

const INTERESTS = [
  'Machine Learning',
  'Engineering',
  'Design',
  'Product',
  'Research',
  'Marketing',
  'Business',
  'Data Science',
]

export default function OnboardingInterestsPage() {
  const router = useRouter()
  const [selected, setSelected] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)

  const toggle = (interest: string) => {
    setSelected((prev) =>
      prev.includes(interest)
        ? prev.filter((i) => i !== interest)
        : [...prev, interest]
    )
    setError(null)
  }

  const handleContinue = async () => {
    if (selected.length === 0) {
      setError('Select at least one interest to continue')
      return
    }
    await onboardingApi.submitStep('interests', { interests: selected })
    router.push('/onboarding/complete')
  }

  return (
    <main className="flex min-h-screen items-center justify-center">
      <div className="w-full max-w-md p-8">
        <p className="mb-1 text-sm text-gray-500">Step 2 of 3</p>
        <h1 className="mb-2 text-2xl font-bold">What are you into?</h1>
        <p className="mb-6 text-sm text-gray-500">
          Select all that apply — you can change these later.
        </p>

        <div className="mb-4 space-y-2" role="group" aria-label="Interests">
          {INTERESTS.map((interest) => (
            <label
              key={interest}
              className="flex cursor-pointer items-center gap-3 rounded border p-3 hover:bg-gray-50"
            >
              <input
                type="checkbox"
                checked={selected.includes(interest)}
                onChange={() => toggle(interest)}
                className="h-4 w-4"
              />
              <span className="text-sm">{interest}</span>
            </label>
          ))}
        </div>

        {error && (
          <p className="mb-4 text-sm text-red-600" role="alert">
            {error}
          </p>
        )}

        <button
          onClick={handleContinue}
          className="w-full rounded bg-black py-2 text-white"
        >
          Continue
        </button>
      </div>
    </main>
  )
}
