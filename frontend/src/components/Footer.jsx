import { Link } from 'react-router-dom';

export default function Footer() {
  return (
    <footer className="border-t border-slate-800 bg-slate-950">
      <div className="mx-auto flex max-w-6xl flex-col gap-3 px-4 py-6 text-xs text-slate-400 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <p>
          <span className="font-semibold text-slate-200">Krikbuzz Live</span> —
          Live Cricket Scores, Predictions &amp; Match Chat
        </p>
        <div className="flex flex-wrap items-center gap-4">
          <Link to="/" className="hover:text-emerald-400">
            Match Centre
          </Link>
          <Link to="/matches/ind-vs-aus-1" className="hover:text-emerald-400">
            Match Details
          </Link>
          <Link to="/login" className="hover:text-emerald-400">
            Login
          </Link>
          <Link to="/signup" className="hover:text-emerald-400">
            Sign Up
          </Link>
        </div>
      </div>
    </footer>
  );
}
