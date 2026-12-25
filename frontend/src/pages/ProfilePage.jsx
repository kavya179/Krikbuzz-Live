import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/useAuth';

export default function ProfilePage() {
  const { user, logout, updateProfile } = useAuth();
  const navigate = useNavigate();

  const [name, setName] = useState(user?.name || '');
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  async function handleSave(event) {
    event.preventDefault();
    setSaving(true);
    setStatusMessage('');
    setErrorMessage('');

    try {
      await updateProfile({ name: name.trim() });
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
      <section className="rounded-xl border border-slate-800 bg-slate-900 p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="inline-block rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-semibold uppercase tracking-wide text-emerald-400">
              {user?.role}
            </span>
            <h1 className="mt-3 text-2xl font-bold text-white">{user?.name}</h1>
            <p className="mt-1 text-sm text-slate-400">{user?.email}</p>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            className="rounded-lg border border-slate-700 bg-slate-950 px-4 py-2 text-xs font-semibold text-slate-200 hover:border-rose-500/50 hover:text-rose-400"
          >
            Logout
          </button>
        </div>

        <form onSubmit={handleSave} className="mt-6 space-y-4 border-t border-slate-800 pt-6">
          <div>
            <label
              htmlFor="profile-name"
              className="block text-xs font-medium text-slate-300"
            >
              Display Name
            </label>
            <input
              id="profile-name"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          {errorMessage && (
            <p
              role="alert"
              className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300"
            >
              {errorMessage}
            </p>
          )}

          {statusMessage && (
            <p className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-300">
              {statusMessage}
            </p>
          )}

          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {saving ? 'Saving...' : 'Save Name'}
          </button>
        </form>
      </section>
    </div>
  );
}
