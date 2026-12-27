export default function Loading({ label = 'Loading...' }) {
  return (
    <div
      className="flex items-center justify-center gap-3 py-8 text-sm font-medium text-slate-600"
      role="status"
      aria-live="polite"
    >
      <span className="h-4 w-4 rounded-full border-2 border-slate-200 border-t-[#007A4D] animate-spin" />
      <span>{label}</span>
    </div>
  );
}

export function MatchCardSkeleton({ count = 2 }) {
  return (
    <div className="grid gap-3 md:grid-cols-2" aria-hidden="true">
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="h-3 w-36 animate-pulse rounded bg-slate-200" />
            <div className="h-4 w-14 animate-pulse rounded bg-slate-200" />
          </div>
          <div className="mt-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="h-4 w-28 animate-pulse rounded bg-slate-200" />
              <div className="h-4 w-20 animate-pulse rounded bg-slate-200" />
            </div>
            <div className="flex items-center justify-between">
              <div className="h-4 w-32 animate-pulse rounded bg-slate-200" />
              <div className="h-4 w-16 animate-pulse rounded bg-slate-200" />
            </div>
          </div>
          <div className="mt-3.5 border-t border-slate-100 pt-2.5">
            <div className="h-3 w-44 animate-pulse rounded bg-slate-100" />
          </div>
        </div>
      ))}
    </div>
  );
}
