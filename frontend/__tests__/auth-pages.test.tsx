import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { LoginForm } from '@/components/auth/LoginForm'
import { SignupForm } from '@/components/auth/SignupForm'
import { MagicLinkForm } from '@/components/auth/MagicLinkForm'
import { OAuthButtons } from '@/components/auth/OAuthButtons'
import { ResetPasswordPage } from '@/components/auth/ResetPasswordPage'

// ─── Mock Next.js router ─────────────────────────────────────────
vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
  }),
}))

// ─── Mock Supabase ────────────────────────────────────────────────
const mockSignInWithPassword = vi.fn()
const mockSignUp = vi.fn()
const mockSignInWithOAuth = vi.fn()
const mockSignInWithOtp = vi.fn()
const mockExchangeCodeForSession = vi.fn().mockResolvedValue({ data: {}, error: null })
const mockGetSession = vi.fn()
const mockRefreshSession = vi.fn()
const mockUpdateSession = vi.fn()

vi.mock('@/lib/supabase/client', () => ({
  getBrowserClient: () => ({
    auth: {
      signInWithPassword: mockSignInWithPassword,
      signUp: mockSignUp,
      signInWithOAuth: mockSignInWithOAuth,
      signInWithOtp: mockSignInWithOtp,
      exchangeCodeForSession: mockExchangeCodeForSession,
      getSession: mockGetSession,
      refreshSession: mockRefreshSession,
      updateSession: mockUpdateSession,
    },
  }),
}))

// ─── Shared setup ─────────────────────────────────────────────────
let user: ReturnType<typeof userEvent.setup>

beforeEach(() => {
  user = userEvent.setup()
  vi.clearAllMocks()
})

// ─── LoginForm Tests ──────────────────────────────────────────────

describe('LoginForm', () => {
  it('shows "Email is required" when submitting empty email', async () => {
    render(<LoginForm />)
    await user.click(screen.getByRole('button', { name: /sign in/i }))
    await waitFor(() => {
      expect(screen.getByText('Email is required')).toBeInTheDocument()
    })
  })

  it('shows "Invalid email" for malformed email', async () => {
    render(<LoginForm />)
    await user.type(screen.getByLabelText(/email/i), 'notanemail')
    await user.click(screen.getByRole('button', { name: /sign in/i }))
    await waitFor(() => {
      expect(screen.getByText('Invalid email')).toBeInTheDocument()
    })
  })

  it('shows user-friendly message on wrong credentials', async () => {
    mockSignInWithPassword.mockResolvedValueOnce({
      data: { user: null },
      error: { message: 'Invalid login credentials' },
    })
    render(<LoginForm />)
    await user.type(screen.getByLabelText(/email/i), 'test@example.com')
    await user.type(screen.getByLabelText(/password/i), 'wrongpassword')
    await user.click(screen.getByRole('button', { name: /sign in/i }))
    await waitFor(() => {
      expect(screen.getByText(/invalid email or password/i)).toBeInTheDocument()
    })
  })
})

// ─── SignupForm Tests ─────────────────────────────────────────────

describe('SignupForm', () => {
  beforeEach(() => {
    // Default: signUp succeeds without error (used when testing validation, not submission)
    mockSignUp.mockResolvedValueOnce({ data: { user: null }, error: null })
  })

  it('shows "Passwords do not match" when they differ', async () => {
    render(<SignupForm />)
    await user.type(screen.getByLabelText(/email/i), 'test@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'Password123')
    await user.type(screen.getByLabelText(/confirm password/i), 'Different123')
    await user.click(screen.getByRole('button', { name: /sign up/i }))
    await waitFor(() => {
      expect(screen.getByText('Passwords do not match')).toBeInTheDocument()
    })
  })

  it('shows "Password must be at least 8 characters" for short password', async () => {
    render(<SignupForm />)
    await user.type(screen.getByLabelText(/email/i), 'test@example.com')
    await user.type(screen.getByLabelText(/^password$/i), 'Short1')
    await user.click(screen.getByRole('button', { name: /sign up/i }))
    await waitFor(() => {
      expect(screen.getByText('Password must be at least 8 characters')).toBeInTheDocument()
    })
  })
})

// ─── MagicLinkForm Tests ─────────────────────────────────────────

describe('MagicLinkForm', () => {
  it('calls signInWithOtp and shows check-your-email state', async () => {
    mockSignInWithOtp.mockResolvedValueOnce({ data: {}, error: null })
    render(<MagicLinkForm />)
    await user.type(screen.getByLabelText(/email/i), 'test@example.com')
    await user.click(screen.getByRole('button', { name: /send magic link/i }))
    await waitFor(() => {
      expect(mockSignInWithOtp).toHaveBeenCalledWith({
        email: 'test@example.com',
        options: { emailRedirectTo: expect.any(String) },
      })
    })
    expect(screen.getByText(/check your email/i)).toBeInTheDocument()
  })
})

// ─── OAuthButtons Tests ───────────────────────────────────────────

describe('OAuthButtons', () => {
  it('Google button calls signInWithOAuth with google provider', () => {
    mockSignInWithOAuth.mockResolvedValueOnce({ data: { url: 'https://example.com' }, error: null })
    render(<OAuthButtons />)
    screen.getByRole('button', { name: /google/i }).click()
    expect(mockSignInWithOAuth).toHaveBeenCalledWith({
      provider: 'google',
      options: { redirectTo: expect.any(String) },
    })
  })
})

// ─── ResetPasswordPage Tests ──────────────────────────────────────

describe('ResetPasswordPage', () => {
  it('calls exchangeCodeForSession when code param is present', async () => {
    mockExchangeCodeForSession.mockResolvedValueOnce({
      data: { session: null },
      error: null,
    })
    // Set window.location.search so the component detects the code param
    const location = new URL('http://localhost/reset-password?code=test-reset-code')
    Object.defineProperty(window, 'location', { value: location, writable: true })

    render(<ResetPasswordPage />)
    // Page component should call exchangeCodeForSession on mount when code is in URL
    await waitFor(() => {
      expect(mockExchangeCodeForSession).toHaveBeenCalled()
    })
  })
})
