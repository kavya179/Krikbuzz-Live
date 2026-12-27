import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/useAuth';

const navLinkClass = ({ isActive }) =>
  `rounded-full px-3.5 py-2 text-sm font-semibold transition-colors ${
    isActive
      ? 'bg-white/16 text-white shadow-inner'
      : 'text-emerald-50/85 hover:bg-white/10 hover:text-white'
  }`;

const mobileNavLinkClass = ({ isActive }) =>
  `rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
    isActive
      ? 'bg-[#e4f5e8] text-[#075c36]'
      : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'
  }`;

export default function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false);
  const { user, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    setMenuOpen(false);
    navigate('/login', { replace: true });
  }

  return (
    <header className="sticky top-0 z-30 border-b border-[#07522f] bg-[#063b28] text-white shadow-[0_8px_24px_rgba(2,57,35,.16)]">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6 lg:px-8">
        <Link to="/" onClick={() => setMenuOpen(false)} className="flex items-center gap-3">
          <span className="cricket-ball ball-float h-10 w-10 shrink-0" aria-hidden="true">
            <span className="absolute inset-0" />
          </span>
          <div className="leading-tight">
            <span className="block text-[17px] font-extrabold tracking-[-.03em] text-white">Krikbuzz Live</span>
            <span className="mt-0.5 block text-[10px] font-semibold uppercase tracking-[.18em] text-emerald-200">The fan-first score centre</span>
          </div>
        </Link>

        <button
          type="button"
          onClick={() => setMenuOpen((prev) => !prev)}
          className="inline-flex items-center justify-center rounded-full border border-white/25 bg-white/10 px-3.5 py-2 text-xs font-bold text-white hover:bg-white/20 md:hidden"
          aria-expanded={menuOpen}
          aria-label="Toggle navigation menu"
        >
          {menuOpen ? 'Close' : 'Menu'}
        </button>

        <nav className="hidden items-center gap-1 md:flex">
          <NavLink to="/" end className={navLinkClass}>Match Centre</NavLink>
          <NavLink to="/leaderboard" className={navLinkClass}>Leaderboard</NavLink>
          {isAuthenticated ? (
            <>
              {user?.role === 'admin' && <NavLink to="/admin" className={navLinkClass}>Admin</NavLink>}
              <NavLink to="/profile" className={navLinkClass}>Profile</NavLink>
              <div className="ml-2 flex items-center gap-2 border-l border-white/20 pl-4">
                <span className="max-w-[140px] truncate text-xs font-bold text-white">{user.name}</span>
                <span className="rounded-full bg-white/12 px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-emerald-100">{user.role}</span>
                <button type="button" onClick={handleLogout} className="rounded-full border border-white/25 bg-white/10 px-3 py-2 text-xs font-bold text-white transition-colors hover:bg-white hover:text-[#075c36]">Logout</button>
              </div>
            </>
          ) : (
            <>
              <NavLink to="/login" className={navLinkClass}>Login</NavLink>
              <Link to="/signup" className="ml-2 rounded-full bg-[#f5c76b] px-4 py-2 text-xs font-extrabold text-[#3d2a08] shadow-sm transition-transform hover:-translate-y-0.5 hover:bg-[#ffd983]">Join the fan club</Link>
            </>
          )}
        </nav>
      </div>

      {menuOpen && (
        <nav className="border-t border-white/10 bg-white px-4 py-3 text-slate-900 shadow-lg md:hidden">
          <div className="flex flex-col gap-1">
            <NavLink to="/" end className={mobileNavLinkClass} onClick={() => setMenuOpen(false)}>Match Centre</NavLink>
            <NavLink to="/leaderboard" className={mobileNavLinkClass} onClick={() => setMenuOpen(false)}>Leaderboard</NavLink>
            {isAuthenticated ? (
              <>
                {user?.role === 'admin' && <NavLink to="/admin" className={mobileNavLinkClass} onClick={() => setMenuOpen(false)}>Admin Dashboard</NavLink>}
                <NavLink to="/profile" className={mobileNavLinkClass} onClick={() => setMenuOpen(false)}>Profile ({user.name})</NavLink>
                <button type="button" onClick={handleLogout} className="mt-1 rounded-xl px-3 py-2.5 text-left text-sm font-semibold text-red-700 hover:bg-red-50">Logout</button>
              </>
            ) : (
              <>
                <NavLink to="/login" className={mobileNavLinkClass} onClick={() => setMenuOpen(false)}>Login</NavLink>
                <NavLink to="/signup" className={mobileNavLinkClass} onClick={() => setMenuOpen(false)}>Join the fan club</NavLink>
              </>
            )}
          </div>
        </nav>
      )}
    </header>
  );
}
