import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useRouter } from 'next/navigation'
import OnboardingProfilePage from '@/app/(onboarding)/onboarding/profile/page'
import OnboardingInterestsPage from '@/app/(onboarding)/onboarding/interests/page'
import OnboardingCompletePage from '@/app/(onboarding)/onboarding/complete/page'

// ─── Mock Next.js router ─────────────────────────────────────────
const mockPush = vi.fn()
const mockReplace = vi.fn()

vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: mockPush,
    replace: mockReplace,
    refresh: vi.fn(),
  }),
}))

// ─── Mock useAuth ────────────────────────────────────────────────
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    session: { user: { id: 'test-user-id', email: 'test@example.com' } },
    isLoading: false,
    isOnboarded: false,
  }),
}))

// ─── Mock API client ─────────────────────────────────────────────
const mockSubmitStep = vi.fn()
const mockUpdateMe = vi.fn()

vi.mock('@/lib/api/client', () => ({
  onboardingApi: {
    submitStep: (...args: unknown[]) => mockSubmitStep(...args),
  },
  usersApi: {
    updateMe: (...args: unknown[]) => mockUpdateMe(...args),
  },
}))

// ─── Shared setup ─────────────────────────────────────────────────
let user: ReturnType<typeof userEvent.setup>

beforeEach(() => {
  user = userEvent.setup()
  vi.clearAllMocks()
  mockSubmitStep.mockResolvedValue({ data: {}, error: null })
  mockUpdateMe.mockResolvedValue({ data: {}, error: null })
})

// ─── OnboardingProfilePage Tests ─────────────────────────────────

describe('OnboardingProfilePage', () => {
  it('shows validation error when display_name is less than 2 characters', async () => {
    render(<OnboardingProfilePage />)
    const input = screen.getByLabelText(/display name/i)
    await user.type(input, 'x')
    await user.click(screen.getByRole('button', { name: /continue/i }))
    await waitFor(() => {
      expect(screen.getByText(/at least 2 characters/i)).toBeInTheDocument()
    })
    expect(mockSubmitStep).not.toHaveBeenCalled()
  })

  it('calls submitStep with step "profile" and display_name on valid submit', async () => {
    render(<OnboardingProfilePage />)
    const input = screen.getByLabelText(/display name/i)
    await user.type(input, 'John Doe')
    await user.click(screen.getByRole('button', { name: /continue/i }))
    await waitFor(() => {
      expect(mockSubmitStep).toHaveBeenCalledWith('profile', {
        display_name: 'John Doe',
      })
    })
  })
})

// ─── OnboardingInterestsPage Tests ────────────────────────────────

describe('OnboardingInterestsPage', () => {
  it('shows "Select at least one" when submitting with no interests selected', async () => {
    render(<OnboardingInterestsPage />)
    await user.click(screen.getByRole('button', { name: /continue/i }))
    await waitFor(() => {
      expect(screen.getByText(/select at least one/i)).toBeInTheDocument()
    })
    expect(mockSubmitStep).not.toHaveBeenCalled()
  })

  it('calls submitStep with step "interests" and selected interests array', async () => {
    render(<OnboardingInterestsPage />)
    // Click on two interest options (checkboxes)
    const checkboxes = screen.getAllByRole('checkbox')
    await user.click(checkboxes[0])
    await user.click(checkboxes[1])
    await user.click(screen.getByRole('button', { name: /continue/i }))
    await waitFor(() => {
      expect(mockSubmitStep).toHaveBeenCalledWith(
        'interests',
        expect.objectContaining({ interests: expect.any(Array) })
      )
    })
    const call = mockSubmitStep.mock.calls[0]
    expect((call[1] as { interests: string[] }).interests).toHaveLength(2)
  })
})

// ─── OnboardingCompletePage Tests ───────────────────────────────

describe('OnboardingCompletePage', () => {
  it('calls step "complete" and PATCH onboarded=true, then redirects to /dashboard', async () => {
    render(<OnboardingCompletePage />)
    await waitFor(() => {
      expect(mockSubmitStep).toHaveBeenCalledWith('complete', {})
    })
    await waitFor(() => {
      expect(mockUpdateMe).toHaveBeenCalledWith({ onboarded: true })
    })
    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith('/dashboard')
    })
  })
})
