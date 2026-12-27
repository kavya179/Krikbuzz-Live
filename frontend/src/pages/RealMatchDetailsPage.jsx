import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import Loading from '../components/Loading';
import AskMatchPanel from '../components/match/AskMatchPanel';
import ScorecardPanel from '../components/match/ScorecardPanel';
import { fetchRealMatchDetail } from '../services/api';

function formatDateTime(isoString) {
  if (!isoString) return '';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

function isMeaningfulInnings(inn) {
  const overs = String(inn?.overs ?? '').trim();
  return (
    Number(inn?.runs || 0) > 0 ||
    Number(inn?.wickets || 0) > 0 ||
    (overs !== '' && overs !== '0' && overs !== '0.0')
  );
}

function formatInningsSummary(inningsList, fallbackScore, status, scoreAvailable) {
  if (Array.isArray(inningsList) && inningsList.length > 0) {
    const active = inningsList.filter(isMeaningfulInnings);
    if (active.length > 0) {
      return active
        .map((inn) => {
          const base = inn.overs
            ? `${inn.runs}/${inn.wickets} (${inn.overs} ov)`
            : `${inn.runs}/${inn.wickets}`;
          return typeof inn.run_rate === 'number' && inn.run_rate > 0
            ? `${base} • RR ${inn.run_rate.toFixed(2)}`
            : base;
        })
        .join(' & ');
    }
  }
  if (fallbackScore && fallbackScore !== '-' && fallbackScore !== '0/0') {
    return String(fallbackScore);
  }
  if (status === 'upcoming') return 'Scheduled';
  if (status === 'live' && scoreAvailable === false) {
    return 'Live score temporarily unavailable';
  }
  return 'Yet to bat';
}

function StatusPill({ status }) {
  if (status === 'live') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded border border-red-200 bg-red-50 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-red-600">
        <span className="h-1.5 w-1.5 rounded-full bg-red-600" />
        LIVE
      </span>
    );
  }
  return (
    <span className="rounded border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-slate-700">
      {status}
    </span>
  );
}

export default function RealMatchDetailsPage() {
  const { slug } = useParams();
  const [state, setState] = useState({
    loading: true,
    error: '',
    refreshError: '',
    match: null,
    attribution: 'Powered by SportScore',
    fetchedAt: '',
    stale: false,
  });
  const [reloadKey, setReloadKey] = useState(0);
  const reqSeqRef = useRef(0);
  const inFlightRef = useRef(false);
  const latestFetchedMsRef = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    const seq = ++reqSeqRef.current;
    inFlightRef.current = true;

    fetchRealMatchDetail(slug, controller.signal)
      .then((data) => {
        if (seq !== reqSeqRef.current) return;
        const incomingMs = data?.fetched_at ? Date.parse(data.fetched_at) : 0;
        if (
          incomingMs &&
          latestFetchedMsRef.current &&
          incomingMs < latestFetchedMsRef.current
        ) {
          return;
        }
        if (incomingMs) {
          latestFetchedMsRef.current = incomingMs;
        }
        setState({
          loading: false,
          error: '',
          refreshError: '',
          match: data?.match || null,
          attribution: data?.attribution || 'Powered by SportScore',
          fetchedAt: data?.fetched_at || '',
          stale: Boolean(data?.stale),
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError' || seq !== reqSeqRef.current) return;
        setState((prev) => {
          const msg =
            err.status === 404
              ? 'Real match not found on SportScore.'
              : err.message || 'Could not load SportScore match details.';
          if (prev.match && err.status !== 404) {
            return {
              ...prev,
              loading: false,
              refreshError: msg,
            };
          }
          return {
            loading: false,
            error: msg,
            refreshError: '',
            match: null,
            attribution: 'Powered by SportScore',
            fetchedAt: '',
            stale: false,
          };
        });
      })
      .finally(() => {
        if (seq === reqSeqRef.current) {
          inFlightRef.current = false;
        }
      });

    return () => controller.abort();
  }, [slug, reloadKey]);

  const liveMatchStatus = state.match?.status;
  useEffect(() => {
    if (liveMatchStatus !== 'live') return undefined;
    const timer = setInterval(() => {
      if (!inFlightRef.current) {
        setReloadKey((k) => k + 1);
      }
    }, 20000);
    return () => clearInterval(timer);
  }, [liveMatchStatus]);

  function handleRetry() {
    if (!state.match) {
      setState((prev) => ({ ...prev, loading: true, error: '' }));
    }
    setReloadKey((k) => k + 1);
  }

  if (state.loading) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white shadow-xs">
        <Loading label="Loading SportScore match details..." />
      </div>
    );
  }

  if (state.error || !state.match) {
    return (
      <div className="space-y-4">
        <Link
          to="/"
          className="inline-block text-xs font-semibold text-slate-600 hover:text-[#007A4D]"
        >
          &larr; Back to Match Centre
        </Link>
        <div
          role="alert"
          className="flex flex-col items-start justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-5 text-sm text-red-800 sm:flex-row sm:items-center"
        >
          <span>{state.error || 'Unable to load match details.'}</span>
          <button
            type="button"
            onClick={handleRetry}
            className="rounded border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  const { match, attribution, fetchedAt, stale, refreshError } = state;
  const scorecardInnings = Array.isArray(match.scorecard?.innings)
    ? match.scorecard.innings
    : [];
  const balls = Array.isArray(match.balls) ? match.balls : [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
        <Link
          to="/"
          className="font-semibold text-slate-600 hover:text-[#007A4D]"
        >
          &larr; Back to Match Centre
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          {fetchedAt && (
            <span className="text-[11px] font-medium text-slate-500">
              Updated {formatDateTime(fetchedAt)}
              {stale ? ' (cached)' : ''}
            </span>
          )}
          {match.status === 'live' && (
            <button
              type="button"
              onClick={handleRetry}
              className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:border-[#007A4D] hover:text-[#007A4D]"
            >
              Refresh Score
            </button>
          )}
          <span className="rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2.5 py-0.5 text-[11px] font-semibold text-[#006B44]">
            {attribution}
          </span>
        </div>
      </div>

      {/* Header Scoreboard */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        {refreshError && (
          <p
            aria-live="polite"
            className="mb-3 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
          >
            {refreshError} Showing last successful update.
          </p>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-medium text-slate-500">
            {match.competition || 'Cricket Match'}
            {match.venue ? ` • ${match.venue}` : ''}
            {match.venue_city ? `, ${match.venue_city}` : ''}
            {match.time ? ` • ${formatDateTime(match.time)}` : ''}
          </span>
          <div className="flex items-center gap-2">
            {match.status_text && (
              <span className="font-medium text-slate-600">
                {match.status_text}
              </span>
            )}
            <StatusPill status={match.status} />
          </div>
        </div>

        <h1 className="mt-2.5 text-xl font-bold text-slate-900 sm:text-2xl">
          {match.home} vs {match.away}
        </h1>

        {match.result_text && (
          <p className="mt-2 inline-block rounded bg-[#E6F4EE] px-2.5 py-1 text-xs font-semibold text-[#006B44]">
            {match.result_text}
          </p>
        )}

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Home
            </span>
            <div className="mt-0.5 flex items-center gap-2">
              {match.home_logo && (
                <img
                  src={match.home_logo}
                  alt=""
                  loading="lazy"
                  onError={(e) => {
                    e.currentTarget.style.display = 'none';
                  }}
                  className="h-5 w-5 shrink-0 rounded-full object-contain"
                />
              )}
              <p className="text-sm font-bold text-slate-900">
                {match.home}
              </p>
            </div>
            <p className="mt-1.5 font-mono text-xl font-bold tabular-nums text-slate-900">
              {formatInningsSummary(
                match.home_innings,
                match.home_score,
                match.status,
                match.score_available
              )}
            </p>
          </div>
          <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Away
            </span>
            <div className="mt-0.5 flex items-center gap-2">
              {match.away_logo && (
                <img
                  src={match.away_logo}
                  alt=""
                  loading="lazy"
                  onError={(e) => {
                    e.currentTarget.style.display = 'none';
                  }}
                  className="h-5 w-5 shrink-0 rounded-full object-contain"
                />
              )}
              <p className="text-sm font-bold text-slate-900">
                {match.away}
              </p>
            </div>
            <p className="mt-1.5 font-mono text-xl font-bold tabular-nums text-slate-800">
              {formatInningsSummary(
                match.away_innings,
                match.away_score,
                match.status,
                match.score_available
              )}
            </p>
          </div>
        </div>
      </section>

      {/* Scorecards with Innings Tabs */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        <ScorecardPanel providerScorecards={scorecardInnings} />
      </section>

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Ball-by-Ball Commentary */}
        <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6 lg:col-span-7">
          <h2 className="border-b border-slate-200 pb-3 text-sm font-bold uppercase tracking-wide text-slate-900">
            Ball-by-Ball Data
          </h2>
          {!match.has_ball_by_ball || balls.length === 0 ? (
            <p className="mt-3 text-sm text-slate-600">
              Ball-by-ball commentary is unavailable from SportScore for this match.
            </p>
          ) : (
            <ul className="mt-4 max-h-96 divide-y divide-slate-200 overflow-y-auto rounded-md border border-slate-200 bg-white">
              {[...balls].reverse().map((b, idx) => (
                <li
                  key={`${b.inning}-${b.over}-${b.ball}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs hover:bg-slate-50"
                >
                  <div className="flex items-center gap-3">
                    <span className="font-mono font-bold tabular-nums text-[#007A4D]">
                      Inn {b.inning} • {b.over}.{b.ball}
                    </span>
                    <span className="font-medium text-slate-800">
                      {b.team}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 font-mono tabular-nums">
                    {b.extra && (
                      <span className="rounded border border-slate-300 bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                        {b.extra}
                      </span>
                    )}
                    <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-bold text-slate-900">
                      {b.runs} {b.runs === 1 ? 'run' : 'runs'}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {/* Disabled Next Delivery Prediction Preview for SportScore matches */}
          <div className="mt-5 rounded-md border border-slate-200 bg-slate-50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-900">
                Predict the Next Delivery
              </h3>
              <span className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[10px] font-bold uppercase text-slate-600">
                Disabled
              </span>
            </div>
            <p className="mt-1.5 text-xs text-slate-600">
              {match.status === 'completed'
                ? 'This match has ended. New predictions are closed.'
                : match.has_ball_by_ball
                  ? 'Next-delivery predictions are unavailable for external SportScore matches; use the interactive Match Centre for live ball predictions.'
                  : 'Unavailable: Verified live ball-by-ball delivery feed is not supplied by SportScore for this match, so next-ball predictions are disabled.'}
            </p>
            {match.status !== 'completed' && (
              <div className="mt-2.5">
                <Link
                  to="/"
                  className="inline-block text-xs font-semibold text-[#007A4D] hover:underline"
                >
                  Open Interactive Match Centre to Play Predictions &rarr;
                </Link>
              </div>
            )}
            <div className="mt-3 grid grid-cols-3 gap-1.5" aria-disabled="true">
              {['Dot ball', '1 run', '2 runs', '3 runs', 'Four', 'Six', 'Wicket', 'Wide', 'No-ball'].map(
                (label) => (
                  <button
                    key={label}
                    type="button"
                    disabled
                    className="cursor-not-allowed rounded border border-slate-200 bg-slate-100 px-2 py-1.5 text-left text-[11px] font-medium text-slate-400"
                  >
                    {label}
                  </button>
                )
              )}
            </div>
          </div>
        </section>

        {/* Match Information */}
        <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6 lg:col-span-5">
          <h2 className="border-b border-slate-200 pb-3 text-sm font-bold uppercase tracking-wide text-slate-900">
            Match Information
          </h2>
          <dl className="mt-3 divide-y divide-slate-200 rounded-md border border-slate-200 bg-slate-50 text-xs">
            <div className="grid grid-cols-3 gap-3 px-4 py-3">
              <dt className="font-semibold text-slate-500">Match</dt>
              <dd className="col-span-2 font-semibold text-slate-900">
                {match.home} vs {match.away}
              </dd>
            </div>
            <div className="grid grid-cols-3 gap-3 px-4 py-3">
              <dt className="font-semibold text-slate-500">Competition</dt>
              <dd className="col-span-2 text-slate-800">
                {match.competition || 'Not specified'}
              </dd>
            </div>
            <div className="grid grid-cols-3 gap-3 px-4 py-3">
              <dt className="font-semibold text-slate-500">Venue</dt>
              <dd className="col-span-2 text-slate-800">
                {match.venue
                  ? `${match.venue}${match.venue_city ? `, ${match.venue_city}` : ''}`
                  : 'Not specified'}
              </dd>
            </div>
            <div className="grid grid-cols-3 gap-3 px-4 py-3">
              <dt className="font-semibold text-slate-500">Start Time</dt>
              <dd className="col-span-2 text-slate-800">
                {formatDateTime(match.time) || 'Not specified'}
              </dd>
            </div>
            <div className="grid grid-cols-3 gap-3 px-4 py-3">
              <dt className="font-semibold text-slate-500">Status</dt>
              <dd className="col-span-2 text-slate-800">
                {match.status_text || match.status}
              </dd>
            </div>
            {match.provider_id && (
              <div className="grid grid-cols-3 gap-3 px-4 py-3">
                <dt className="font-semibold text-slate-500">Provider ID</dt>
                <dd className="col-span-2 font-mono text-slate-700">
                  {match.provider_id}
                </dd>
              </div>
            )}
          </dl>
          {Array.isArray(match.stats) && match.stats.length > 0 && (
            <div className="mt-4 space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Match Statistics
              </h3>
              <ul className="divide-y divide-slate-200 rounded-md border border-slate-200 bg-slate-50 text-xs">
                {match.stats.map((st, sIdx) => (
                  <li
                    key={sIdx}
                    className="flex items-center justify-between gap-3 px-3.5 py-2"
                  >
                    <span className="font-medium text-slate-600">
                      {st.name || st.label || `Stat ${sIdx + 1}`}
                    </span>
                    <span className="font-mono font-semibold text-slate-900">
                      {st.home !== undefined && st.away !== undefined
                        ? `${st.home} vs ${st.away}`
                        : String(st.value ?? '')}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>

      {/* Ask the Match AI Assistant (uses SportScore scorecards, lineups & deliveries) */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        <AskMatchPanel key={match.slug} matchId={match.slug} isRealMatch />
      </section>
    </div>
  );
}
