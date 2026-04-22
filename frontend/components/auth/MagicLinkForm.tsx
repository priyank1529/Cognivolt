'use client'

import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { getBrowserClient } from '@/lib/supabase/client'

const magicLinkSchema = z.object({
  email: z.string().min(1, 'Email is required').email('Invalid email'),
})

type MagicLinkFormData = z.infer<typeof magicLinkSchema>

export function MagicLinkForm() {
  const [sent, setSent] = useState(false)
  const [globalError, setGlobalError] = useState<string | null>(null)
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<MagicLinkFormData>({
    resolver: zodResolver(magicLinkSchema),
    mode: 'onBlur',
  })

  const onSubmit = async (data: MagicLinkFormData) => {
    setGlobalError(null)
    const supabase = getBrowserClient()
    const { error } = await supabase.auth.signInWithOtp({
      email: data.email,
      options: { emailRedirectTo: `${window.location.origin}/auth/callback` },
    })

    if (error) {
      setGlobalError(error.message)
    } else {
      setSent(true)
    }
  }

  if (sent) {
    return (
      <div role="status" aria-live="polite" className="text-center">
        <p className="font-medium">Check your email</p>
        <p className="mt-1 text-sm text-gray-500">
          We sent a magic link to your inbox.
        </p>
      </div>
    )
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
      {globalError && (
        <div role="alert" className="text-sm text-red-600">
          {globalError}
        </div>
      )}

      <div>
        <label htmlFor="magic-email" className="block text-sm font-medium">
          Email
        </label>
        <input
          id="magic-email"
          type="email"
          autoComplete="email"
          {...register('email')}
          className="mt-1 w-full rounded border px-3 py-2"
        />
        {errors.email && (
          <p className="mt-1 text-sm text-red-600" role="alert">
            {errors.email.message}
          </p>
        )}
      </div>

      <button type="submit" className="w-full rounded bg-black py-2 text-white">
        Send magic link
      </button>
    </form>
  )
}
