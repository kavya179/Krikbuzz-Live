import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import Loading from '../components/Loading';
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

function formatInningsSummary(inningsList, fallbackScore, status) {
  if (Array.isArray(inningsList) && inningsList.length > 0) {
    return inningsList
      .map((inn) =>
        inn.overs
          ? `${inn.runs}/${inn.wickets} (${inn.overs} ov)`
          : `${inn.runs}/${inn.wickets}`
      )
      .join(' & ');
  }
  if (fallbackScore) return String(fallbackScore);
  return status === 'upcoming' ? 'Scheduled' : 'Yet to bat';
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
    match: null,
    attribution: 'Powered by SportScore',
  });
  const [reloadKey, setReloadKey] = useState(0);
  const [selectedInningsIndex, setSelectedInningsIndex] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    fetchRealMatchDetail(slug, controller.signal)
      .then((data) => {
        setState({
          loading: false,
          error: '',
          match: data?.match || null,
          attribution: data?.attribution || 'Powered by SportScore',
        });
        setSelectedInningsIndex(0);
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setState({
          loading: false,
          error:
            err.status === 404
              ? 'Real match not found on SportScore.'
              : err.message || 'Could not load SportScore match details.',
          match: null,
          attribution: 'Powered by SportScore',
        });
      });

    return () => controller.abort();
  }, [slug, reloadKey]);

  function handleRetry() {
    setState((prev) => ({ ...prev, loading: true, error: '' }));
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

  const { match, attribution } = state;
  const scorecardInnings = Array.isArray(match.scorecard?.innings)
    ? match.scorecard.innings
    : [];
  const activeScorecard =
    scorecardInnings[selectedInningsIndex] || scorecardInnings[0] || null;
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
        <span className="rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2.5 py-0.5 text-[11px] font-semibold text-[#006B44]">
          {attribution}
        </span>
      </div>

      {/* Header Scoreboard */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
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
            <p className="mt-0.5 text-sm font-bold text-slate-900">
              {match.home}
            </p>
            <p className="mt-1.5 font-mono text-xl font-bold tabular-nums text-slate-900">
              {formatInningsSummary(
                match.home_innings,
                match.home_score,
                match.status
              )}
            </p>
          </div>
          <div className="rounded-md border border-slate-200 bg-slate-50 p-4">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Away
            </span>
            <p className="mt-0.5 text-sm font-bold text-slate-900">
              {match.away}
            </p>
            <p className="mt-1.5 font-mono text-xl font-bold tabular-nums text-slate-800">
              {formatInningsSummary(
                match.away_innings,
                match.away_score,
                match.status
              )}
            </p>
          </div>
        </div>
      </section>

      {/* Scorecards with Innings Tabs */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
          <h2 className="text-sm font-bold uppercase tracking-wide text-slate-900">
            Scorecard
          </h2>
          {scorecardInnings.length > 1 && (
            <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Innings scorecards">
              {scorecardInnings.map((inn, idx) => (
                <button
                  key={inn.inning ?? idx}
                  type="button"
                  role="tab"
                  aria-selected={selectedInningsIndex === idx}
                  onClick={() => setSelectedInningsIndex(idx)}
                  className={`rounded px-3 py-1 text-xs font-semibold transition-colors ${
                    selectedInningsIndex === idx
                      ? 'bg-[#007A4D] text-white'
                      : 'border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  Innings {inn.inning ?? idx + 1}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="mt-4">
          {scorecardInnings.length === 0 ? (
            <p className="text-sm text-slate-600">
              Detailed batting and bowling scorecard is not available from SportScore for this match.
            </p>
          ) : (
            activeScorecard && (
              <div className="space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs">
                  <span className="font-bold text-[#006B44]">
                    Innings {activeScorecard.inning ?? selectedInningsIndex + 1}
                  </span>
                  <span className="font-mono font-semibold tabular-nums text-slate-800">
                    Total: {activeScorecard.batting_runs ?? 0} • Extras:{' '}
                    {activeScorecard.extras ?? 0}
                  </span>
                </div>

                {Array.isArray(activeScorecard.batting) &&
                  activeScorecard.batting.length > 0 && (
                    <div className="overflow-x-auto rounded-md border border-slate-200">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                          <tr>
                            <th className="px-3.5 py-2.5">Batter</th>
                            <th className="px-3.5 py-2.5">Dismissal</th>
                            <th className="px-3.5 py-2.5 text-right">R</th>
                            <th className="px-3.5 py-2.5 text-right">B</th>
                            <th className="px-3.5 py-2.5 text-right">4s</th>
                            <th className="px-3.5 py-2.5 text-right">6s</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200 bg-white">
                          {activeScorecard.batting.map((batter, bIdx) => (
                            <tr
                              key={`${batter.name}-${bIdx}`}
                              className="hover:bg-slate-50"
                            >
                              <td className="whitespace-nowrap px-3.5 py-2.5 font-semibold text-slate-900">
                                {batter.name}
                              </td>
                              <td className="px-3.5 py-2.5 text-slate-600">
                                {batter.dismissal ||
                                  (batter.out ? 'out' : 'not out')}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono font-bold tabular-nums text-slate-900">
                                {batter.runs ?? 0}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                                {batter.balls ?? 0}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                                {batter.fours ?? 0}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                                {batter.sixes ?? 0}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                {Array.isArray(activeScorecard.bowling) &&
                  activeScorecard.bowling.length > 0 && (
                    <div className="overflow-x-auto rounded-md border border-slate-200">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                          <tr>
                            <th className="px-3.5 py-2.5">Bowler</th>
                            <th className="px-3.5 py-2.5 text-right">O</th>
                            <th className="px-3.5 py-2.5 text-right">M</th>
                            <th className="px-3.5 py-2.5 text-right">R</th>
                            <th className="px-3.5 py-2.5 text-right">W</th>
                            <th className="px-3.5 py-2.5 text-right">Econ</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200 bg-white">
                          {activeScorecard.bowling.map((bowler, bwIdx) => (
                            <tr
                              key={`${bowler.name}-${bwIdx}`}
                              className="hover:bg-slate-50"
                            >
                              <td className="whitespace-nowrap px-3.5 py-2.5 font-semibold text-slate-900">
                                {bowler.name}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-700">
                                {bowler.overs ?? 0}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                                {bowler.maidens ?? 0}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-700">
                                {bowler.runs ?? 0}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono font-bold tabular-nums text-[#007A4D]">
                                {bowler.wickets ?? 0}
                              </td>
                              <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                                {bowler.econ ?? '-'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
              </div>
            )
          )}
        </div>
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
          </dl>
        </section>
      </div>
    </div>
  );
}
