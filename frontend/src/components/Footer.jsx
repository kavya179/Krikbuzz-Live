import { Link } from 'react-router-dom';

export default function Footer() {
  return (
    <footer className="border-t border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl flex-col gap-3 px-4 py-5 text-xs text-slate-600 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <p>
          <span className="font-bold text-slate-900">Krikbuzz Live</span> —
          Live Cricket Scores, Schedules, Predictions &amp; Match Commentary
        </p>
        <div className="flex flex-wrap items-center gap-4 font-medium">
          <Link to="/" className="text-slate-600 hover:text-[#007A4D]">
            Match Centre
          </Link>
          <Link to="/login" className="text-slate-600 hover:text-[#007A4D]">
            Login
          </Link>
          <Link to="/signup" className="text-slate-600 hover:text-[#007A4D]">
            Sign Up
          </Link>
        </div>
      </div>
    </footer>
  );
}
