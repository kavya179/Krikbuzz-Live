export default function Loading({ label = 'Loading...' }) {
  return (
    <div
      className="flex items-center justify-center gap-3 py-8 text-sm text-slate-400"
      role="status"
      aria-live="polite"
    >
      <span className="h-4 w-4 rounded-full border-2 border-slate-700 border-t-emerald-400 animate-spin" />
      <span>{label}</span>
    </div>
  );
}
