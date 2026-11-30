import { cn } from '../lib/cn'

type SkeletonProps = {
  lines?: number
  className?: string
}

export function Skeleton({ lines = 1, className }: SkeletonProps) {
  return (
    <div aria-hidden="true" className={cn('flex flex-col gap-2.5', className)}>
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={index}
          className="h-3 animate-pulse rounded-xs bg-sunk motion-reduce:animate-none"
          style={{ width: index === lines - 1 && lines > 1 ? '62%' : '100%' }}
        />
      ))}
    </div>
  )
}
