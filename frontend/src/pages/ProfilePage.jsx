import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/useAuth';
import { fetchMyPredictionSummary } from '../services/api';

export default function ProfilePage() {
  const { user, logout, updateProfile } = useAuth();
  const navigate = useNavigate();

  const [name, setName] = useState(user?.name || '');
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [stats, setStats] = useState(null);

  useEffect(() => {
    if (user?.role !== 'fan') return undefined;
    const controller = new AbortController();

    fetchMyPredictionSummary(controller.signal)
      .then((data) => {
        if (data?.summary) {
          setStats(data.summary);
        }
      })
      .catch(() => {
        // Non-blocking profile stats load.
      });

    return () => controller.abort();
  }, [user?.role]);

  async function handleSave(event) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setErrorMessage('Display name cannot be empty.');
      return;
    }

    setSaving(true);
    setStatusMessage('');
    setErrorMessage('');

    try {
      await updateProfile({ name: trimmed });
      setStatusMessage('Profile updated.');
    } catch (err) {
      setErrorMessage(err.message || 'Could not update profile.');
    } finally {
      setSaving(false);
    }
  }

  function handleLogout() {
    logout();
    navigate('/login', { replace: true });
  }

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section className="rounded-lg border border-slate-200 bg-white p-6 shadow-xs sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="inline-block rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider text-[#006B44]">
              {user?.role}
            </span>
            <h1 className="mt-2.5 text-2xl font-bold text-slate-900">
              {user?.name}
            </h1>
            <p className="mt-1 text-sm text-slate-600">{user?.email}</p>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition-colors hover:border-red-300 hover:bg-red-50 hover:text-red-700"
          >
            Logout
          </button>
        </div>

        {user?.role === 'fan' && (
          <div className="mt-5 grid grid-cols-3 gap-3 rounded-md border border-slate-200 bg-slate-50 p-3.5 text-center sm:text-left">
            <div>
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Total Points
              </span>
              <span className="font-mono text-lg font-bold tabular-nums text-[#006B44]">
                {stats ? stats.total_points : 0} pts
              </span>
            </div>
            <div>
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Accuracy
              </span>
              <span className="font-mono text-lg font-bold tabular-nums text-slate-900">
                {stats ? stats.accuracy : 0}%
              </span>
            </div>
            <div>
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Correct Picks
              </span>
              <span className="font-mono text-lg font-bold tabular-nums text-slate-900">
                {stats ? stats.correct_predictions : 0}/
                {stats ? stats.scored_predictions : 0}
              </span>
            </div>
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <Link
            to="/leaderboard"
            className="rounded border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:border-[#007A4D] hover:text-[#007A4D]"
          >
            View Leaderboard
          </Link>
          <Link
            to="/"
            className="rounded border border-[#B7E1CD] bg-[#E6F4EE] px-3 py-1.5 text-xs font-semibold text-[#006B44] hover:bg-[#007A4D] hover:text-white"
          >
            Match Centre
          </Link>
        </div>

        <form
          onSubmit={handleSave}
          className="mt-6 space-y-4 border-t border-slate-200 pt-6"
        >
          <div>
            <label
              htmlFor="profile-name"
              className="block text-xs font-semibold text-slate-700"
            >
              Display Name
            </label>
            <input
              id="profile-name"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
            />
          </div>

          {errorMessage && (
            <p
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
            >
              {errorMessage}
            </p>
          )}

          {statusMessage && (
            <p
              role="status"
              className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3 text-xs font-medium text-[#005C3A]"
            >
              {statusMessage}
            </p>
          )}

          <button
            type="submit"
            disabled={saving}
            className="rounded-md bg-[#007A4D] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {saving ? 'Saving...' : 'Save Name'}
          </button>
        </form>
      </section>
    </div>
  );
}
