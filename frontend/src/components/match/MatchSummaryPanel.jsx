import { useEffect, useState } from 'react';
import Loading from '../Loading';
import { useAuth } from '../../context/useAuth';
import { fetchMatchSummary, refreshMatchSummary } from '../../services/api';

export default function MatchSummaryPanel({ matchId, deliveryCount = 0 }) {
  const { isAuthenticated } = useAuth();
  const [state, setState] = useState({
    loading: true,
    refreshing: false,
    error: '',
    data: null,
  });
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!matchId) return undefined;
    const controller = new AbortController();

    fetchMatchSummary(matchId, controller.signal)
      .then((payload) => {
        setState({
          loading: false,
          refreshing: false,
          error: '',
          data: payload,
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setState({
          loading: false,
          refreshing: false,
          error: err.message || 'Could not load AI Match Summary.',
          data: null,
        });
      });

    return () => controller.abort();
  }, [matchId, reloadKey]);

  async function handleRefresh() {
    setState((prev) => ({ ...prev, refreshing: true, error: '' }));
    try {
      const payload = isAuthenticated
        ? await refreshMatchSummary(matchId)
        : await fetchMatchSummary(matchId);
      setState({
        loading: false,
        refreshing: false,
        error: '',
        data: payload,
      });
    } catch (err) {
      setState((prev) => ({
        ...prev,
        loading: false,
        refreshing: false,
        error: err.message || 'Could not refresh AI Match Summary.',
      }));
    }
  }

  function handleRetry() {
    setState((prev) => ({ ...prev, loading: true, error: '' }));
    setReloadKey((k) => k + 1);
  }

  const data = state.data;
  const summary = data?.summary;
  const hasNewDeliveries =
    typeof data?.latest_seq === 'number' && deliveryCount > data.latest_seq;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
            AI Match Summary
          </h3>
          <p className="mt-0.5 text-xs text-slate-600">
            Grounded strictly in stored scoreboard, innings, and delivery data.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {data?.available && (
            <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              {data.cached ? 'Cached' : 'Updated'} • Seq #{data.latest_seq}
            </span>
          )}
          <button
            type="button"
            onClick={handleRefresh}
            disabled={state.loading || state.refreshing}
            className="rounded border border-[#007A4D] bg-[#E6F4EE] px-3 py-1.5 text-xs font-semibold text-[#006B44] transition-colors hover:bg-[#007A4D] hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
          >
            {state.refreshing
              ? 'Refreshing...'
              : hasNewDeliveries
                ? 'Refresh Summary (New Balls)'
                : 'Refresh Summary'}
          </button>
        </div>
      </div>

      {state.loading ? (
        <Loading label="Loading AI match summary..." />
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
      ) : !data?.available || !summary ? (
        <div className="rounded-md border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
          {data?.reason ||
            'Insufficient match data yet. AI Match Summary becomes available once deliveries are recorded.'}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE]/50 p-4">
            <span className="block text-[11px] font-bold uppercase tracking-wider text-[#006B44]">
              Current Match Situation
            </span>
            <p className="mt-1 text-sm font-medium text-slate-900">
              {summary.match_situation}
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Innings Overview
              </span>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
                {summary.innings_overview}
              </p>
            </div>
            <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Important Wickets
              </span>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
                {summary.important_wickets}
              </p>
            </div>
            <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Batting Performance
              </span>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
                {summary.batting_performance}
              </p>
            </div>
            <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Bowling Performance
              </span>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
                {summary.bowling_performance}
              </p>
            </div>
          </div>

          {Array.isArray(summary.highlights) && summary.highlights.length > 0 && (
            <div className="rounded-md border border-slate-200 bg-white p-4">
              <span className="block text-[11px] font-bold uppercase tracking-wider text-slate-700">
                Key Highlights
              </span>
              <ol className="mt-2.5 space-y-2 text-xs text-slate-800">
                {summary.highlights.map((item, idx) => (
                  <li key={idx} className="flex items-start gap-2.5">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-[#007A4D] font-mono text-[11px] font-bold text-white">
                      {idx + 1}
                    </span>
                    <span className="pt-0.5 leading-relaxed">{item}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
