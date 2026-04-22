import Skeleton from './Skeleton'

export default function CardSkeleton() {
  return (
    <div className="rounded border border-gray-200 p-4 space-y-2" aria-hidden="true">
      <Skeleton height="1.125rem" width="60%" />
      <Skeleton height="0.875rem" width="90%" />
      <Skeleton height="0.875rem" width="75%" />
    </div>
  )
}
