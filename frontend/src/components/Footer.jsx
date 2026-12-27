import { Link } from 'react-router-dom';

export default function Footer() {
  return (
    <footer className="border-t border-[#d7e5db] bg-[#f8fbf8]">
      <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-7 text-xs text-slate-600 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#dff3e4] text-sm">🏏</span>
          <p><span className="font-extrabold text-[#075c36]">Krikbuzz Live</span><span className="mx-2 text-slate-300">•</span>Scores, stories, predictions &amp; match-day energy</p>
        </div>
        <div className="flex flex-wrap items-center gap-4 font-semibold">
          <Link to="/" className="transition-colors hover:text-[#087044]">Match Centre</Link>
          <Link to="/leaderboard" className="transition-colors hover:text-[#087044]">Leaderboard</Link>
          <Link to="/login" className="transition-colors hover:text-[#087044]">Login</Link>
          <Link to="/signup" className="transition-colors hover:text-[#087044]">Sign Up</Link>
        </div>
      </div>
    </footer>
  );
}
