import CardSkeleton from './CardSkeleton'

interface ListSkeletonProps {
  count?: number
}

export default function ListSkeleton({ count = 5 }: ListSkeletonProps) {
  return (
    <div className="space-y-3" aria-hidden="true">
      {Array.from({ length: count }).map((_, i) => (
        <CardSkeleton key={i} />
      ))}
    </div>
  )
}
