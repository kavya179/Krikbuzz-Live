import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/useAuth';
import {
  fetchMatchLeaderboard,
  fetchMatchPredictions,
  submitMatchPrediction,
} from '../../services/api';
import Loading from '../Loading';

const BUCKETS = [
  { id: '0-5', label: '0–5 runs', hint: 'Tight over' },
  { id: '6-10', label: '6–10 runs', hint: 'Steady scoring' },
  { id: '11+', label: '11+ runs', hint: 'Big over' },
];

function computeNextPredictableOver(currentInnings, deliveries) {
  if (!currentInnings) return null;
  const candidate = Math.floor(currentInnings.legal_balls / 6);
  const started =
    currentInnings.legal_balls > candidate * 6 ||
    deliveries.some(
      (d) => d.innings === currentInnings.id && d.over_number === candidate
    );
  return started ? candidate + 1 : candidate;
}

export default function PredictionsPanel({
  match,
  deliveries,
  overRefreshToken,
  ballRefreshToken = 0,
}) {
  const { user, isAuthenticated } = useAuth();
  const location = useLocation();
  const isFan = isAuthenticated && user?.role === 'fan';

  const currentInnings = match?.current_innings || null;
  const nextPredictableOver = useMemo(
    () => computeNextPredictableOver(currentInnings, deliveries),
    [currentInnings, deliveries]
  );

  // Over prediction state
  const [selectedBucket, setSelectedBucket] = useState('6-10');
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [submitSuccess, setSubmitSuccess] = useState('');
  const [predictionsState, setPredictionsState] = useState({
    loading: isFan,
    error: '',
    items: [],
  });
  const [leaderboardState, setLeaderboardState] = useState({
    loading: true,
    error: '',
    entries: [],
  });

  useEffect(() => {
    if (!match?.id) return undefined;
    const controller = new AbortController();

    fetchMatchLeaderboard(match.id, controller.signal)
      .then((data) => {
        setLeaderboardState({
          loading: false,
          error: '',
          entries: Array.isArray(data?.leaderboard) ? data.leaderboard : [],
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setLeaderboardState({
          loading: false,
          error: err.message || 'Failed to load leaderboard.',
          entries: [],
        });
      });

    return () => controller.abort();
  }, [match?.id, overRefreshToken, ballRefreshToken]);

  useEffect(() => {
    if (!match?.id || !isFan) return undefined;
    const controller = new AbortController();

    fetchMatchPredictions(match.id, controller.signal)
      .then((data) => {
        setPredictionsState({
          loading: false,
          error: '',
          items: Array.isArray(data) ? data : [],
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setPredictionsState({
          loading: false,
          error: err.message || 'Failed to load your predictions.',
          items: [],
        });
      });

    return () => controller.abort();
  }, [match?.id, isFan, overRefreshToken]);

  const displayedPredictions = useMemo(() => {
    if (!isFan) return [];
    return predictionsState.items.map((pred) => {
      const overStarted = deliveries.some(
        (d) => d.innings === pred.innings && d.over_number === pred.over_number
      );
      return overStarted && !pred.is_locked
        ? { ...pred, is_locked: true }
        : pred;
    });
  }, [isFan, predictionsState.items, deliveries]);

  const existingForNextOver = useMemo(() => {
    if (!currentInnings || nextPredictableOver === null) return null;
    return (
      displayedPredictions.find(
        (p) =>
          p.innings === currentInnings.id &&
          p.over_number === nextPredictableOver
      ) || null
    );
  }, [displayedPredictions, currentInnings, nextPredictableOver]);

  const predictionsClosed =
    match?.status === 'completed' ||
    !currentInnings ||
    currentInnings.wickets >= 10;

  async function handleSubmit(event) {
    event.preventDefault();
    if (!match?.id || !currentInnings || nextPredictableOver === null) return;

    setSubmitting(true);
    setSubmitError('');
    setSubmitSuccess('');

    try {
      const created = await submitMatchPrediction(match.id, {
        innings_id: currentInnings.id,
        over_number: nextPredictableOver,
        predicted_bucket: selectedBucket,
      });
      setPredictionsState((prev) => ({
        ...prev,
        items: [...prev.items, created],
      }));
      setSubmitSuccess(
        `Prediction "${created.predicted_bucket}" submitted for Over ${created.over_number + 1}.`
      );
    } catch (err) {
      if (err.status === 401) {
        setSubmitError('Please log in as a fan to submit a prediction.');
      } else if (err.status === 403) {
        setSubmitError('Only fan accounts can submit over predictions.');
      } else {
        setSubmitError(err.message || 'Could not submit prediction.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      {/* Over Predictions + Match Leaderboard */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-5">
          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
                Predict Next Over Runs
              </h3>
              {currentInnings && nextPredictableOver !== null && !predictionsClosed && (
                <span className="rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2.5 py-0.5 font-mono text-xs font-bold tabular-nums text-[#006B44]">
                  Innings {currentInnings.innings_number} • Over{' '}
                  {nextPredictableOver + 1}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-slate-600">
              10 pts for exact range, 3 pts for adjacent range. Predictions lock automatically once the over begins.
            </p>

            {!isAuthenticated ? (
              <div className="mt-4 rounded-md border border-slate-200 bg-white p-4 text-xs text-slate-700">
                <p>Sign in with a fan account to submit over predictions.</p>
                <div className="mt-3 flex gap-2.5">
                  <Link
                    to="/login"
                    state={{ from: location }}
                    className="rounded bg-[#007A4D] px-3.5 py-1.5 font-semibold text-white hover:bg-[#00633E]"
                  >
                    Login
                  </Link>
                  <Link
                    to="/signup"
                    className="rounded border border-slate-300 bg-white px-3.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100"
                  >
                    Sign Up
                  </Link>
                </div>
              </div>
            ) : !isFan ? (
              <p className="mt-4 rounded-md border border-slate-200 bg-white p-3 text-xs text-slate-700">
                Predictions are restricted to fan accounts (current role:{' '}
                <span className="font-bold uppercase text-slate-900">{user?.role}</span>).
              </p>
            ) : predictionsClosed ? (
              <p className="mt-4 rounded-md border border-slate-200 bg-white p-3 text-xs text-slate-600">
                {match?.status === 'completed'
                  ? 'This match has ended. New predictions are closed.'
                  : 'Predictions are closed because there is no active innings.'}
              </p>
            ) : existingForNextOver ? (
              <div className="mt-4 space-y-3">
                {submitSuccess && (
                  <p
                    role="status"
                    className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3 text-xs font-medium text-[#005C3A]"
                  >
                    {submitSuccess}
                  </p>
                )}
                <div className="rounded-md border border-[#B7E1CD] bg-white p-3.5 text-xs text-slate-800">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span>
                      Submitted for Over {existingForNextOver.over_number + 1}:{' '}
                      <strong className="font-mono text-[#006B44]">
                        {existingForNextOver.predicted_bucket}
                      </strong>
                    </span>
                    <span className="rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-bold uppercase text-slate-700">
                      {existingForNextOver.is_locked ? 'Locked' : 'Open'}
                    </span>
                  </div>
                </div>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="mt-4 space-y-4">
                <div className="grid grid-cols-3 gap-2">
                  {BUCKETS.map((bucket) => (
                    <button
                      key={bucket.id}
                      type="button"
                      onClick={() => {
                        setSelectedBucket(bucket.id);
                        setSubmitError('');
                      }}
                      className={`rounded-md border p-3 text-left transition-colors ${
                        selectedBucket === bucket.id
                          ? 'border-[#007A4D] bg-[#E6F4EE] text-slate-900'
                          : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50'
                      }`}
                    >
                      <span
                        className={`block font-mono text-sm font-bold ${
                          selectedBucket === bucket.id
                            ? 'text-[#006B44]'
                            : 'text-slate-900'
                        }`}
                      >
                        {bucket.id}
                      </span>
                      <span className="mt-0.5 block text-[11px] text-slate-500">
                        {bucket.hint}
                      </span>
                    </button>
                  ))}
                </div>

                {submitError && (
                  <p
                    role="alert"
                    className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
                  >
                    {submitError}
                  </p>
                )}

                {submitSuccess && (
                  <p
                    role="status"
                    className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3 text-xs font-medium text-[#005C3A]"
                  >
                    {submitSuccess}
                  </p>
                )}

                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full rounded-md bg-[#007A4D] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {submitting ? 'Submitting...' : `Submit Prediction (${selectedBucket})`}
                </button>
              </form>
            )}
          </div>

          {isFan && (
            <div className="rounded-lg border border-slate-200 bg-white p-4 sm:p-5">
              <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
                Your Predictions
              </h3>
              {predictionsState.loading ? (
                <Loading label="Loading predictions..." />
              ) : predictionsState.error ? (
                <p role="alert" className="mt-3 text-xs font-medium text-red-700">
                  {predictionsState.error}
                </p>
              ) : displayedPredictions.length === 0 ? (
                <p className="mt-3 text-xs text-slate-500">
                  You have not submitted any predictions for this match yet.
                </p>
              ) : (
                <ul className="mt-3 divide-y divide-slate-200 text-xs">
                  {displayedPredictions.map((pred) => (
                    <li
                      key={pred.id}
                      className="flex flex-wrap items-center justify-between gap-2 py-2.5"
                    >
                      <div>
                        <span className="font-semibold text-slate-900">
                          Inn {pred.innings_number} • Over {pred.over_number + 1}
                        </span>
                        <span className="ml-2 rounded border border-slate-200 bg-slate-100 px-2 py-0.5 font-mono font-bold text-[#006B44]">
                          {pred.predicted_bucket}
                        </span>
                      </div>

                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                            pred.is_scored
                              ? 'bg-[#E6F4EE] text-[#006B44]'
                              : pred.is_locked
                                ? 'bg-slate-200 text-slate-700'
                                : 'border border-slate-200 bg-slate-50 text-slate-600'
                          }`}
                        >
                          {pred.is_scored
                            ? `Scored: +${pred.points_awarded} pts (${pred.actual_runs} runs)`
                            : pred.is_locked
                              ? 'Locked'
                              : 'Open'}
                        </span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        {/* Match Leaderboard Rankings Table */}
        <div className="rounded-lg border border-slate-200 bg-white p-4 sm:p-5">
          <div className="flex items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
              Match Leaderboard
            </h3>
            <span className="text-[11px] font-medium text-slate-500">
              Updates after each scored delivery &amp; over
            </span>
          </div>

          {leaderboardState.loading ? (
            <Loading label="Loading leaderboard..." />
          ) : leaderboardState.error ? (
            <p role="alert" className="mt-3 text-xs font-medium text-red-700">
              {leaderboardState.error}
            </p>
          ) : leaderboardState.entries.length === 0 ? (
            <p className="mt-4 text-xs text-slate-500">
              No leaderboard scores yet. Points are awarded after the first completed over.
            </p>
          ) : (
            <div className="mt-3 overflow-x-auto rounded-md border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                  <tr>
                    <th className="px-3 py-2.5">Rank</th>
                    <th className="px-3 py-2.5">Fan</th>
                    <th className="px-3 py-2.5 text-right">Hits</th>
                    <th className="px-3 py-2.5 text-right">Points</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {leaderboardState.entries.map((entry) => {
                    const isSelf = user?.id === entry.user_id;
                    return (
                      <tr
                        key={entry.user_id}
                        className={isSelf ? 'bg-[#E6F4EE]/50' : 'hover:bg-slate-50'}
                      >
                        <td className="whitespace-nowrap px-3 py-2.5 font-mono font-bold tabular-nums text-[#007A4D]">
                          #{entry.rank}
                        </td>
                        <td className="px-3 py-2.5 font-semibold text-slate-900">
                          {entry.name}
                          {isSelf && (
                            <span className="ml-1.5 text-[10px] font-bold text-[#007A4D]">
                              (You)
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono tabular-nums text-slate-600">
                          {entry.exact_hits}/{entry.scored_predictions}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono font-bold tabular-nums text-slate-900">
                          {entry.total_points}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
