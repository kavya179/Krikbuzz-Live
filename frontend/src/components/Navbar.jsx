import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/useAuth';

const navLinkClass = ({ isActive }) =>
  `rounded px-3 py-1.5 text-sm font-medium transition-colors ${
    isActive
      ? 'bg-white/15 text-white'
      : 'text-emerald-50/90 hover:bg-white/10 hover:text-white'
  }`;

const mobileNavLinkClass = ({ isActive }) =>
  `rounded px-3 py-2 text-sm font-medium transition-colors ${
    isActive
      ? 'bg-[#E6F4EE] text-[#006B44]'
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
    <header className="sticky top-0 z-30 border-b border-[#00633E] bg-[#007A4D] text-white shadow-xs">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-2.5 sm:px-6">
        <Link
          to="/"
          onClick={() => setMenuOpen(false)}
          className="flex items-center gap-2.5"
        >
          <span className="flex h-8 w-8 items-center justify-center rounded bg-white text-xs font-extrabold tracking-tight text-[#007A4D] shadow-xs">
            KL
          </span>
          <div className="leading-tight">
            <span className="block text-base font-bold tracking-tight text-white">
              Krikbuzz Live
            </span>
            <span className="block text-[11px] font-medium text-emerald-100">
              Cricket Match Centre
            </span>
          </div>
        </Link>

        <button
          type="button"
          onClick={() => setMenuOpen((prev) => !prev)}
          className="inline-flex items-center justify-center rounded border border-white/30 bg-white/10 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-white/20 md:hidden"
          aria-expanded={menuOpen}
          aria-label="Toggle navigation menu"
        >
          {menuOpen ? 'Close' : 'Menu'}
        </button>

        <nav className="hidden items-center gap-1 md:flex">
          <NavLink to="/" end className={navLinkClass}>
            Match Centre
          </NavLink>
          <NavLink to="/leaderboard" className={navLinkClass}>
            Leaderboard
          </NavLink>

          {isAuthenticated ? (
            <>
              {user?.role === 'admin' && (
                <NavLink to="/admin" className={navLinkClass}>
                  Admin
                </NavLink>
              )}
              <NavLink to="/profile" className={navLinkClass}>
                Profile
              </NavLink>
              <div className="ml-2 flex items-center gap-2 border-l border-white/20 pl-3">
                <span className="max-w-[140px] truncate text-xs font-semibold text-white">
                  {user.name}
                </span>
                <span className="rounded bg-white/15 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-50">
                  {user.role}
                </span>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded border border-white/30 bg-white/10 px-2.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-white hover:text-[#006B44]"
                >
                  Logout
                </button>
              </div>
            </>
          ) : (
            <>
              <NavLink to="/login" className={navLinkClass}>
                Login
              </NavLink>
              <Link
                to="/signup"
                className="ml-1.5 rounded bg-white px-3.5 py-1.5 text-xs font-bold text-[#006B44] transition-colors hover:bg-emerald-50"
              >
                Sign Up
              </Link>
            </>
          )}
        </nav>
      </div>

      {menuOpen && (
        <nav className="border-t border-slate-200 bg-white px-4 py-3 text-slate-900 shadow-md md:hidden">
          <div className="flex flex-col gap-1">
            <NavLink
              to="/"
              end
              className={mobileNavLinkClass}
              onClick={() => setMenuOpen(false)}
            >
              Match Centre
            </NavLink>
            <NavLink
              to="/leaderboard"
              className={mobileNavLinkClass}
              onClick={() => setMenuOpen(false)}
            >
              Leaderboard
            </NavLink>

            {isAuthenticated ? (
              <>
                {user?.role === 'admin' && (
                  <NavLink
                    to="/admin"
                    className={mobileNavLinkClass}
                    onClick={() => setMenuOpen(false)}
                  >
                    Admin Dashboard
                  </NavLink>
                )}
                <NavLink
                  to="/profile"
                  className={mobileNavLinkClass}
                  onClick={() => setMenuOpen(false)}
                >
                  Profile ({user.name})
                </NavLink>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="mt-1 rounded px-3 py-2 text-left text-sm font-medium text-red-700 hover:bg-red-50"
                >
                  Logout
                </button>
              </>
            ) : (
              <>
                <NavLink
                  to="/login"
                  className={mobileNavLinkClass}
                  onClick={() => setMenuOpen(false)}
                >
                  Login
                </NavLink>
                <NavLink
                  to="/signup"
                  className={mobileNavLinkClass}
                  onClick={() => setMenuOpen(false)}
                >
                  Sign Up
                </NavLink>
              </>
            )}
          </div>
        </nav>
      )}
    </header>
  );
}
