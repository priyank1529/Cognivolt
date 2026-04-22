'use client'

import { useEffect } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useRouter } from 'next/navigation'
import { onboardingApi } from '@/lib/api/client'

const profileSchema = z.object({
  display_name: z
    .string()
    .min(2, 'Display name must be at least 2 characters')
    .max(50, 'Display name must be under 50 characters'),
})

type ProfileFormData = z.infer<typeof profileSchema>

export default function OnboardingProfilePage() {
  const router = useRouter()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ProfileFormData>({
    resolver: zodResolver(profileSchema),
    mode: 'onBlur',
  })

  const onSubmit = async (data: ProfileFormData) => {
    await onboardingApi.submitStep('profile', { display_name: data.display_name })
    router.push('/onboarding/interests')
  }

  return (
    <main className="flex min-h-screen items-center justify-center">
      <div className="w-full max-w-md p-8">
        <p className="mb-1 text-sm text-gray-500">Step 1 of 3</p>
        <h1 className="mb-6 text-2xl font-bold">Create your profile</h1>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <div>
            <label htmlFor="display-name" className="block text-sm font-medium">
              Display name
            </label>
            <input
              id="display-name"
              type="text"
              autoComplete="name"
              {...register('display_name')}
              className="mt-1 w-full rounded border px-3 py-2"
            />
            {errors.display_name && (
              <p className="mt-1 text-sm text-red-600" role="alert">
                {errors.display_name.message}
              </p>
            )}
          </div>

          <button
            type="submit"
            className="w-full rounded bg-black py-2 text-white"
          >
            Continue
          </button>
        </form>
      </div>
    </main>
  )
}
