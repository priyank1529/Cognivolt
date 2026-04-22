'use client'

import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useRouter } from 'next/navigation'
import { getBrowserClient } from '@/lib/supabase/client'

const loginSchema = z.object({
  email: z.string().min(1, 'Email is required').email('Invalid email'),
  password: z.string().min(1, 'Password is required'),
})

type LoginFormData = z.infer<typeof loginSchema>

const SUPABASE_ERROR_MESSAGES: Record<string, string> = {
  'Invalid login credentials': 'Invalid email or password',
  'Email not confirmed': 'Please confirm your email address',
  'User not found': 'Invalid email or password',
}

export function LoginForm() {
  const [globalError, setGlobalError] = useState<string | null>(null)
  const router = useRouter()
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
  })

  const onSubmit = async (data: LoginFormData) => {
    setGlobalError(null)
    const supabase = getBrowserClient()
    const { data: authData, error } = await supabase.auth.signInWithPassword(data)

    if (error) {
      const message = SUPABASE_ERROR_MESSAGES[error.message] ?? 'Something went wrong. Please try again.'
      setGlobalError(message)
      return
    }

    const isOnboarded = authData.user?.user_metadata?.onboarded === true
    router.replace(isOnboarded ? '/dashboard' : '/onboarding/profile')
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
      {globalError && (
        <div role="alert" className="text-sm text-red-600">
          {globalError}
        </div>
      )}

      <div>
        <label htmlFor="login-email" className="block text-sm font-medium">
          Email
        </label>
        <input
          id="login-email"
          type="email"
          autoComplete="email"
          aria-describedby={errors.email ? 'login-email-error' : undefined}
          {...register('email')}
          className="mt-1 w-full rounded border px-3 py-2"
        />
        {errors.email && (
          <p id="login-email-error" className="mt-1 text-sm text-red-600" role="alert">
            {errors.email.message}
          </p>
        )}
      </div>

      <div>
        <label htmlFor="login-password" className="block text-sm font-medium">
          Password
        </label>
        <input
          id="login-password"
          type="password"
          autoComplete="current-password"
          {...register('password')}
          className="mt-1 w-full rounded border px-3 py-2"
        />
        {errors.password && (
          <p className="mt-1 text-sm text-red-600" role="alert">
            {errors.password.message}
          </p>
        )}
      </div>

      <button
        type="submit"
        disabled={isSubmitting}
        className="w-full rounded bg-black py-2 text-white disabled:opacity-50"
      >
        {isSubmitting ? 'Signing in…' : 'Sign in'}
      </button>
    </form>
  )
}
