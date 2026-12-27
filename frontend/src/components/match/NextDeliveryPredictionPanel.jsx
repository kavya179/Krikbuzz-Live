import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/useAuth';
import {
  fetchNextBallPredictions,
  submitNextBallPrediction,
} from '../../services/api';
import Loading from '../Loading';

const NEXT_DELIVERY_OUTCOMES = [
  { id: 'dot', label: 'Dot ball', short: '0' },
  { id: '1', label: '1 run', short: '1' },
  { id: '2', label: '2 runs', short: '2' },
  { id: '3', label: '3 runs', short: '3' },
  { id: '4', label: 'Four', short: '4' },
  { id: '6', label: 'Six', short: '6' },
  { id: 'wicket', label: 'Wicket', short: 'W' },
  { id: 'wide', label: 'Wide', short: 'WD' },
  { id: 'no_ball', label: 'No-ball', short: 'NB' },
];

export default function NextDeliveryPredictionPanel({
  match,
  deliveries,
  ballRefreshToken = 0,
}) {
  const { user, isAuthenticated } = useAuth();
  const location = useLocation();
  const isFan = isAuthenticated && user?.role === 'fan';

  const currentInnings = match?.current_innings || null;
  const [selectedOutcome, setSelectedOutcome] = useState('dot');
  const [submittingBall, setSubmittingBall] = useState(false);
  const [ballError, setBallError] = useState('');
  const [ballSuccess, setBallSuccess] = useState('');
  const [nextBallState, setNextBallState] = useState({
    loadedMatchId: null,
    available: false,
    unavailableReason: '',
    nextSeq: null,
    summary: null,
    matchSummary: null,
    items: [],
  });

  useEffect(() => {
    if (!match?.id || !isFan) return undefined;
    const controller = new AbortController();

    fetchNextBallPredictions(match.id, controller.signal)
      .then((data) => {
        setNextBallState({
          loadedMatchId: match.id,
          available: Boolean(data?.available),
          unavailableReason: data?.unavailable_reason || '',
          nextSeq: data?.next_sequence_number ?? null,
          summary: data?.summary || null,
          matchSummary: data?.match_summary || null,
          items: Array.isArray(data?.predictions) ? data.predictions : [],
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setNextBallState((prev) => ({
          ...prev,
          loadedMatchId: match.id,
          available: false,
          unavailableReason:
            err.status === 404
              ? 'Next-delivery predictions unavailable.'
              : err.message || 'Could not load next-delivery prediction state.',
        }));
      });

    return () => controller.abort();
  }, [match?.id, isFan, ballRefreshToken]);

  const isLoading = Boolean(
    isFan && match?.id && nextBallState.loadedMatchId !== match.id
  );

  const currentInningsDeliveries = useMemo(() => {
    if (!currentInnings) return [];
    return deliveries.filter((d) => d.innings === currentInnings.id);
  }, [deliveries, currentInnings]);

  const effectiveNextBallSeq = useMemo(() => {
    if (!currentInnings) return null;
    const maxLiveSeq = currentInningsDeliveries.reduce(
      (max, d) => (d.sequence_number > max ? d.sequence_number : max),
      0
    );
    const liveCandidate = maxLiveSeq + 1;
    if (typeof nextBallState.nextSeq === 'number') {
      return Math.max(nextBallState.nextSeq, liveCandidate);
    }
    return liveCandidate;
  }, [currentInnings, currentInningsDeliveries, nextBallState.nextSeq]);

  const existingForNextBall = useMemo(() => {
    if (!currentInnings || effectiveNextBallSeq === null) return null;
    const found = nextBallState.items.find(
      (p) =>
        p.innings === currentInnings.id &&
        p.target_sequence_number === effectiveNextBallSeq
    );
    if (!found) return null;
    const alreadyRecorded = currentInningsDeliveries.some(
      (d) => d.sequence_number >= found.target_sequence_number
    );
    return alreadyRecorded && !found.is_locked
      ? { ...found, is_locked: true }
      : found;
  }, [
    nextBallState.items,
    currentInnings,
    effectiveNextBallSeq,
    currentInningsDeliveries,
  ]);

  const predictionsClosed =
    match?.status === 'completed' ||
    !currentInnings ||
    currentInnings.wickets >= 10;

  async function handleNextBallSubmit(event) {
    event.preventDefault();
    if (!match?.id || !currentInnings || effectiveNextBallSeq === null) return;

    setSubmittingBall(true);
    setBallError('');
    setBallSuccess('');

    try {
      const created = await submitNextBallPrediction(match.id, {
        innings_id: currentInnings.id,
        target_sequence_number: effectiveNextBallSeq,
        predicted_outcome: selectedOutcome,
      });
      setNextBallState((prev) => ({
        ...prev,
        items: [created, ...prev.items],
      }));
      setBallSuccess(
        `Locked in "${created.predicted_label}" for Ball #${created.target_sequence_number} (+10 pts if correct).`
      );
    } catch (err) {
      if (err.status === 401) {
        setBallError('Please log in as a fan to predict the next delivery.');
      } else if (err.status === 403) {
        setBallError('Only fan accounts can participate in delivery predictions.');
      } else {
        setBallError(err.message || 'Could not submit delivery prediction.');
      }
    } finally {
      setSubmittingBall(false);
    }
  }

  return (
    <section
      aria-label="Predict the Next Delivery"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-200 pb-3.5">
        <div>
          <h2 className="text-sm font-bold uppercase tracking-wide text-slate-900">
            Predict the Next Delivery
          </h2>
          <p className="mt-0.5 text-xs text-slate-600">
            Call the next ball outcome. Correct = +10 pts, Incorrect = 0 pts.
          </p>
        </div>
        {currentInnings && effectiveNextBallSeq !== null && !predictionsClosed && (
          <span className="rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2.5 py-0.5 font-mono text-xs font-bold tabular-nums text-[#006B44]">
            Inn {currentInnings.innings_number} • Delivery #{effectiveNextBallSeq}
          </span>
        )}
      </div>

      {/* Fan Stats Strip */}
      {isFan && nextBallState.summary && (
        <div className="mt-4 grid grid-cols-3 gap-2.5 rounded-md border border-[#B7E1CD] bg-[#E6F4EE]/60 p-3 text-center sm:text-left">
          <div>
            <span className="block text-[10px] font-bold uppercase tracking-wider text-slate-500">
              Total Points
            </span>
            <span className="font-mono text-base font-bold tabular-nums text-[#006B44]">
              {nextBallState.summary.total_points} pts
            </span>
          </div>
          <div>
            <span className="block text-[10px] font-bold uppercase tracking-wider text-slate-500">
              Accuracy
            </span>
            <span className="font-mono text-base font-bold tabular-nums text-slate-900">
              {nextBallState.summary.accuracy}%
            </span>
          </div>
          <div>
            <span className="block text-[10px] font-bold uppercase tracking-wider text-slate-500">
              Correct Picks
            </span>
            <span className="font-mono text-base font-bold tabular-nums text-slate-900">
              {nextBallState.summary.correct_predictions}/
              {nextBallState.summary.scored_predictions}
            </span>
          </div>
        </div>
      )}

      {isFan && nextBallState.matchSummary && match?.status === 'completed' && (
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          <span className="font-semibold text-slate-800">Your Match Performance</span>
          <span className="font-mono font-bold text-[#006B44]">
            {nextBallState.matchSummary.total_points} pts •{' '}
            {nextBallState.matchSummary.correct_predictions}/
            {nextBallState.matchSummary.scored_predictions} correct (
            {nextBallState.matchSummary.accuracy}%)
          </span>
        </div>
      )}

      {match?.status === 'completed' ? (
        <div className="mt-4 space-y-3">
          <p className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs font-medium text-slate-700">
            This match has ended. New predictions are closed.
          </p>
          {isFan && !isLoading && nextBallState.items.length === 0 && (
            <p className="text-xs text-slate-500">
              No next-ball predictions were submitted during this match.
            </p>
          )}
        </div>
      ) : !isAuthenticated ? (
        <div className="mt-4 space-y-3">
          <div className="grid grid-cols-3 gap-1.5" aria-label="Prediction choices preview">
            {NEXT_DELIVERY_OUTCOMES.map((opt) => (
              <div
                key={opt.id}
                className="flex items-center justify-between rounded border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs font-medium text-slate-500"
              >
                <span>{opt.label}</span>
                <span className="font-mono text-[10px] font-bold text-slate-400">
                  {opt.short}
                </span>
              </div>
            ))}
          </div>
          <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs text-slate-700">
            <p>
              Sign in with a fan account to lock in your next-ball prediction and climb the leaderboard.
            </p>
            <div className="mt-3 flex flex-wrap gap-2.5">
              <Link
                to="/login"
                state={{ from: location }}
                className="rounded bg-[#007A4D] px-3.5 py-1.5 font-semibold text-white hover:bg-[#00633E]"
              >
                Login to Predict
              </Link>
              <Link
                to="/signup"
                className="rounded border border-slate-300 bg-white px-3.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100"
              >
                Sign Up
              </Link>
            </div>
          </div>
        </div>
      ) : !isFan ? (
        <p className="mt-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
          Next-delivery predictions are open to fan accounts only.
        </p>
      ) : isLoading ? (
        <Loading label="Loading next-delivery game..." />
      ) : predictionsClosed || !nextBallState.available ? (
        <p className="mt-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
          <span className="font-semibold text-slate-800">Unavailable:</span>{' '}
          {nextBallState.unavailableReason || 'No upcoming delivery available to predict.'}
        </p>
      ) : existingForNextBall ? (
        <div className="mt-4 space-y-2.5">
          {ballSuccess && (
            <p
              role="status"
              className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3 text-xs font-medium text-[#005C3A]"
            >
              {ballSuccess}
            </p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#B7E1CD] bg-[#E6F4EE]/30 p-3.5 text-xs">
            <div>
              <span className="text-slate-800">
                Your pick for Delivery #{existingForNextBall.target_sequence_number}:{' '}
                <strong className="text-[#006B44]">
                  {existingForNextBall.predicted_label}
                </strong>
              </span>
              {!existingForNextBall.is_scored && (
                <span className="mt-0.5 block text-[11px] text-slate-500">
                  Waiting for actual delivery...
                </span>
              )}
            </div>
            <span
              className={`rounded px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                existingForNextBall.is_scored
                  ? existingForNextBall.is_correct
                    ? 'bg-[#E6F4EE] text-[#006B44]'
                    : 'bg-slate-200 text-slate-700'
                  : 'border border-slate-200 bg-slate-100 text-slate-700'
              }`}
            >
              {existingForNextBall.is_scored
                ? existingForNextBall.is_correct
                  ? 'Correct (+10 pts)'
                  : 'Incorrect (0 pts)'
                : 'Prediction Locked'}
            </span>
          </div>
        </div>
      ) : (
        <form onSubmit={handleNextBallSubmit} className="mt-4 space-y-3.5">
          <div className="grid grid-cols-3 gap-2">
            {NEXT_DELIVERY_OUTCOMES.map((opt) => (
              <button
                key={opt.id}
                type="button"
                aria-label={opt.label}
                onClick={() => {
                  setSelectedOutcome(opt.id);
                  setBallError('');
                }}
                className={`flex items-center justify-between rounded-md border px-2.5 py-2 text-left text-xs font-semibold transition-colors ${
                  selectedOutcome === opt.id
                    ? 'border-[#007A4D] bg-[#E6F4EE] text-[#006B44]'
                    : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50'
                }`}
              >
                <span className="truncate">{opt.label}</span>
                <span className="ml-1.5 shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-slate-700">
                  {opt.short}
                </span>
              </button>
            ))}
          </div>

          {ballError && (
            <p
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
            >
              {ballError}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-[11px] font-medium text-slate-500">
              Status: Waiting for prediction
            </span>
            <button
              type="submit"
              disabled={submittingBall}
              className="rounded-md bg-[#007A4D] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submittingBall ? 'Locking...' : 'Predict Next Ball'}
            </button>
          </div>
        </form>
      )}

      {isFan && nextBallState.items.length > 0 && (
        <div className="mt-5 border-t border-slate-200 pt-4">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
            Next-Ball Prediction History
          </h3>
          <ul className="mt-2 divide-y divide-slate-200 rounded-md border border-slate-200 bg-white text-xs">
            {nextBallState.items.slice(0, 8).map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
              >
                <div>
                  <span className="font-semibold text-slate-900">
                    Inn {item.innings_number} • Ball #{item.target_sequence_number}
                  </span>
                  <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-800">
                    Pick: {item.predicted_label}
                  </span>
                  {item.actual_label && (
                    <span className="ml-2 text-slate-500">
                      Actual: {item.actual_label}
                    </span>
                  )}
                </div>
                <span
                  className={`rounded px-2 py-0.5 text-[11px] font-bold ${
                    item.is_scored
                      ? item.is_correct
                        ? 'bg-[#E6F4EE] text-[#006B44]'
                        : 'bg-slate-100 text-slate-600'
                      : 'bg-slate-200 text-slate-700'
                  }`}
                >
                  {item.is_scored
                    ? item.is_correct
                      ? `Correct (+${item.points_awarded} pts)`
                      : 'Incorrect (0 pts)'
                    : 'Prediction Locked'}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
