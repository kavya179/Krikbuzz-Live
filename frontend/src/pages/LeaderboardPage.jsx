import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Loading from '../components/Loading';
import { useAuth } from '../context/useAuth';
import { fetchGlobalLeaderboard } from '../services/api';

export default function LeaderboardPage() {
  const { user } = useAuth();
  const [reloadKey, setReloadKey] = useState(0);
  const [state, setState] = useState({
    loading: true,
    error: '',
    entries: [],
  });

  useEffect(() => {
    const controller = new AbortController();

    fetchGlobalLeaderboard(controller.signal)
      .then((data) => {
        setState({
          loading: false,
          error: '',
          entries: Array.isArray(data?.leaderboard) ? data.leaderboard : [],
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setState({
          loading: false,
          error: err.message || 'Could not load global leaderboard.',
          entries: [],
        });
      });

    return () => controller.abort();
  }, [reloadKey]);

  function handleRetry() {
    setState((prev) => ({ ...prev, loading: true, error: '' }));
    setReloadKey((k) => k + 1);
  }

  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <span className="inline-block rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider text-[#006B44]">
              Season Standings
            </span>
            <h1 className="mt-2 text-2xl font-bold text-slate-900">
              Fan Prediction Leaderboard
            </h1>
            <p className="mt-0.5 text-sm text-slate-600">
              Top fans ranked by total prediction points across all matches.
            </p>
          </div>
          <Link
            to="/"
            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:border-[#007A4D] hover:text-[#007A4D]"
          >
            &larr; Match Centre
          </Link>
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        {state.loading ? (
          <Loading label="Loading leaderboard rankings..." />
        ) : state.error ? (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-red-800"
          >
            <span>{state.error}</span>
            <button
              type="button"
              onClick={handleRetry}
              className="rounded border border-red-300 bg-white px-3 py-1.5 font-semibold text-red-800 hover:bg-red-100"
            >
              Retry
            </button>
          </div>
        ) : state.entries.length === 0 ? (
          <div className="py-8 text-center text-sm text-slate-500">
            No scored predictions yet. Open a live match and play Next Delivery Predictions!
          </div>
        ) : (
          <div className="overflow-x-auto rounded-md border border-slate-200">
            <table className="w-full text-left text-xs sm:text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                <tr>
                  <th className="px-4 py-3">Rank</th>
                  <th className="px-4 py-3">Fan</th>
                  <th className="px-4 py-3 text-right">Accuracy</th>
                  <th className="px-4 py-3 text-right">Correct Predictions</th>
                  <th className="px-4 py-3 text-right">Total Points</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {state.entries.map((entry) => {
                  const isSelf = user?.id === entry.user_id;
                  return (
                    <tr
                      key={entry.user_id}
                      className={isSelf ? 'bg-[#E6F4EE]/50' : 'hover:bg-slate-50'}
                    >
                      <td className="whitespace-nowrap px-4 py-3 font-mono font-bold tabular-nums text-[#007A4D]">
                        #{entry.rank}
                      </td>
                      <td className="px-4 py-3 font-semibold text-slate-900">
                        {entry.name}
                        {isSelf && (
                          <span className="ml-2 text-[11px] font-bold text-[#007A4D]">
                            (You)
                          </span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono tabular-nums text-slate-600">
                        {Number(entry.accuracy || 0).toFixed(1)}%
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono tabular-nums text-slate-600">
                        {entry.exact_hits}/{entry.scored_predictions}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono font-bold tabular-nums text-slate-900">
                        {entry.total_points}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
