interface SkeletonProps {
  height?: string
  width?: string
  className?: string
}

export default function Skeleton({ height = '1rem', width = '100%', className = '' }: SkeletonProps) {
  return (
    <div
      className={`animate-pulse rounded bg-gray-200 ${className}`}
      style={{ height, width }}
      aria-hidden="true"
    />
  )
}
