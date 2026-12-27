import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { MatchCardSkeleton } from '../components/Loading';
import { useAuth } from '../context/useAuth';
import {
  checkBackendHealth,
  fetchMatches,
  fetchMyPredictionSummary,
  fetchRealMatches,
} from '../services/api';

const STATUS_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'live', label: 'Live' },
  { id: 'upcoming', label: 'Upcoming' },
  { id: 'completed', label: 'Completed' },
];

function getStatusBadge(status, labelOverride) {
  if (status === 'live') {
    return (
      <span className="live-pulse inline-flex items-center gap-1.5 rounded-full border border-red-200 bg-red-50 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-red-600">
        <span className="h-1.5 w-1.5 rounded-full bg-red-600" />
        LIVE
      </span>
    );
  }
  if (status === 'upcoming') {
    return (
      <span className="rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-700">
        {labelOverride || 'Upcoming'}
      </span>
    );
  }
  return (
    <span className="rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#006B44]">
      {labelOverride || 'Result'}
    </span>
  );
}

function formatMatchTime(isoString) {
  if (!isoString) return '';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

function getTeamScore(match, teamName) {
  const normalizedTeam = teamName.toLowerCase();
  const inningsList = Array.isArray(match.innings) ? match.innings : [];
  const teamInnings = inningsList
    .filter((inn) => inn.batting_team?.toLowerCase() === normalizedTeam)
    .at(-1);

  if (teamInnings) {
    return `${teamInnings.total_runs}/${teamInnings.wickets} (${teamInnings.overs} ov)`;
  }

  const innings = match.current_innings;
  if (!innings) {
    return match.status === 'upcoming' ? 'Scheduled' : 'No innings yet';
  }
  if (innings.batting_team.toLowerCase() === normalizedTeam) {
    return `${innings.total_runs}/${innings.wickets} (${innings.overs} ov)`;
  }
  if (innings.bowling_team.toLowerCase() === normalizedTeam) {
    if (match.status === 'completed') {
      if (inningsList.length > 0) return 'Did not bat';
      return innings.innings_number === 2 ? '1st Innings' : 'Completed';
    }
    return 'Bowling';
  }
  return '-';
}

function isMeaningfulRealInnings(inn) {
  const overs = String(inn?.overs ?? '').trim();
  return (
    Number(inn?.runs || 0) > 0 ||
    Number(inn?.wickets || 0) > 0 ||
    (overs !== '' && overs !== '0' && overs !== '0.0')
  );
}

function formatRealTeamScore(inningsList, fallbackScore, status, scoreAvailable) {
  if (Array.isArray(inningsList) && inningsList.length > 0) {
    const active = inningsList.filter(isMeaningfulRealInnings);
    if (active.length > 0) {
      return active
        .map((inn) =>
          inn.overs
            ? `${inn.runs}/${inn.wickets} (${inn.overs} ov)`
            : `${inn.runs}/${inn.wickets}`
        )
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

function RealMatchCard({ match, horizontal = false }) {
  return (
    <Link
      to={`/matches/real/${encodeURIComponent(match.slug)}`}
      className={`cricket-card group block p-5 ${
        horizontal ? 'w-[280px] shrink-0 sm:w-[310px]' : ''
      }`}
    >
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <span className="eyebrow min-w-0 truncate text-[#6b8175]">
          {match.competition || 'Cricket'}
        </span>
        <span className="shrink-0">{getStatusBadge(match.status)}</span>
      </div>

      <div className="mt-5 space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2">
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
            <span className="min-w-0 truncate text-sm font-bold text-slate-900 group-hover:text-[#087044]">
              {match.home}
            </span>
          </div>
          <span className="score-number shrink-0 font-mono text-base text-slate-900">
            {formatRealTeamScore(
              match.home_innings,
              match.home_score,
              match.status,
              match.score_available
            )}
          </span>
        </div>
        <div className="flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2">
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
            <span className="min-w-0 truncate text-sm font-bold text-slate-900 group-hover:text-[#087044]">
              {match.away}
            </span>
          </div>
          <span className="score-number shrink-0 font-mono text-base font-bold tabular-nums text-slate-700">
            {formatRealTeamScore(
              match.away_innings,
              match.away_score,
              match.status,
              match.score_available
            )}
          </span>
        </div>
      </div>

      <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-[#e8f0ea] pt-3 text-xs">
        <span className="truncate text-slate-500">
          {match.status_text || formatMatchTime(match.time)}
        </span>
        {match.result_text ? (
          <span className="truncate font-bold text-[#087044]">
            {match.result_text}
          </span>
        ) : (
          <span className="font-bold text-[#087044] group-hover:underline">
            Scorecard &rarr;
          </span>
        )}
      </div>
    </Link>
  );
}

export default function HomePage() {
  const { user, isAuthenticated } = useAuth();
  const isFan = isAuthenticated && user?.role === 'fan';

  const [health, setHealth] = useState({ loading: true, ok: false, label: '' });
  const [statusFilter, setStatusFilter] = useState('all');
  const [reloadKey, setReloadKey] = useState(0);
  const [matchesState, setMatchesState] = useState({
    loading: true,
    error: '',
    items: [],
  });
  const [realReloadKey, setRealReloadKey] = useState(0);
  const [realMatchesState, setRealMatchesState] = useState({
    loading: true,
    error: '',
    refreshError: '',
    items: [],
    attribution: 'Powered by SportScore',
    lastUpdatedAt: '',
    stale: false,
  });
  const realSeqRef = useRef(0);
  const realInFlightRef = useRef(false);
  const [fanSummary, setFanSummary] = useState(null);

  useEffect(() => {
    const controller = new AbortController();

    checkBackendHealth(controller.signal)
      .then((data) => {
        setHealth({
          loading: false,
          ok: data?.status === 'ok',
          label: data?.status === 'ok' ? 'API Online' : 'API Degraded',
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setHealth({
          loading: false,
          ok: false,
          label: 'API Offline',
        });
      });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const filterValue = statusFilter === 'all' ? undefined : statusFilter;

    fetchMatches({ status: filterValue, signal: controller.signal })
      .then((data) => {
        setMatchesState({
          loading: false,
          error: '',
          items: Array.isArray(data) ? data : [],
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setMatchesState({
          loading: false,
          error: err.message || 'Failed to load matches.',
          items: [],
        });
      });

    return () => controller.abort();
  }, [statusFilter, reloadKey]);

  useEffect(() => {
    const controller = new AbortController();
    const filterValue = statusFilter === 'all' ? undefined : statusFilter;
    const reqSeq = ++realSeqRef.current;
    realInFlightRef.current = true;

    fetchRealMatches({ status: filterValue, signal: controller.signal })
      .then((data) => {
        if (reqSeq !== realSeqRef.current) return;
        const incoming = Array.isArray(data?.matches) ? data.matches : [];
        const strictlyFiltered =
          filterValue === 'live'
            ? incoming.filter((m) => m.status === 'live')
            : filterValue === 'upcoming'
              ? incoming.filter((m) => m.status === 'upcoming')
              : filterValue === 'completed'
                ? incoming.filter((m) => m.status === 'completed')
                : incoming;

        setRealMatchesState({
          loading: false,
          error: '',
          refreshError: '',
          items: strictlyFiltered,
          attribution: data?.attribution || 'Powered by SportScore',
          lastUpdatedAt: data?.fetched_at || new Date().toISOString(),
          stale: Boolean(data?.stale),
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError' || reqSeq !== realSeqRef.current) return;
        setRealMatchesState((prev) => {
          const hasExisting = prev.items.length > 0;
          const msg =
            err.message ||
            'Live SportScore cricket feed is currently unavailable.';
          return {
            ...prev,
            loading: false,
            // Preserve valid previously loaded matches on temporary refresh failure
            error: hasExisting ? '' : msg,
            refreshError: hasExisting ? msg : '',
            attribution: prev.attribution || 'Powered by SportScore',
          };
        });
      })
      .finally(() => {
        if (reqSeq === realSeqRef.current) {
          realInFlightRef.current = false;
        }
      });

    return () => controller.abort();
  }, [statusFilter, realReloadKey]);

  // Automatic 30s background refresh without overlapping polls
  useEffect(() => {
    const timer = setInterval(() => {
      if (!realInFlightRef.current) {
        setRealReloadKey((prev) => prev + 1);
      }
    }, 30000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!isFan) return undefined;
    const controller = new AbortController();

    fetchMyPredictionSummary(controller.signal)
      .then((data) => {
        if (data?.summary) {
          setFanSummary(data.summary);
        }
      })
      .catch(() => {
        // Silently ignore if summary endpoint is unmocked in isolated UI tests.
      });

    return () => controller.abort();
  }, [isFan]);

  function handleFilterChange(nextStatus) {
    setMatchesState((prev) => ({ ...prev, loading: true, error: '' }));
    setRealMatchesState((prev) => ({ ...prev, loading: true, error: '' }));
    setStatusFilter(nextStatus);
  }

  function handleRetry() {
    setMatchesState((prev) => ({ ...prev, loading: true, error: '' }));
    setReloadKey((prev) => prev + 1);
  }

  function handleRealRetry() {
    if (realMatchesState.items.length === 0) {
      setRealMatchesState((prev) => ({ ...prev, loading: true, error: '' }));
    }
    setRealReloadKey((prev) => prev + 1);
  }

  const featuredLiveMatches = useMemo(
    () => realMatchesState.items.filter((m) => m.status === 'live'),
    [realMatchesState.items]
  );

  const tournamentSections = useMemo(() => {
    const nonLive = realMatchesState.items.filter((m) => m.status !== 'live');
    const grouped = new Map();
    for (const match of nonLive) {
      const key = match.competition || 'Cricket Fixtures & Results';
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key).push(match);
    }
    return Array.from(grouped.entries());
  }, [realMatchesState.items]);

  return (
    <div className="space-y-7">
      {/* Compact Editorial Sub-Header & Filter Toolbar */}
      <section className="hero-panel p-5 sm:p-7">
        <video className="hero-video" autoPlay muted loop playsInline aria-hidden="true">
          <source src="/stadium-atmosphere.mp4" type="video/mp4" />
        </video>
        <div className="hero-video-overlay" aria-hidden="true" />
        <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative z-[1] max-w-2xl">
            <div className="mb-3 flex items-center gap-3">
              <span className="cricket-ball h-9 w-9" aria-hidden="true" />
              <span className="eyebrow text-emerald-200">Match day starts here</span>
            </div>
            <h1 className="text-3xl font-black tracking-[-.045em] text-white sm:text-4xl">
              Live Cricket Scores &amp; Match Centre
            </h1>
            <p className="mt-2 max-w-xl text-sm leading-6 text-emerald-50/85 sm:text-base">
              Real-time international &amp; domestic scoreboards alongside interactive simulated fixtures.
            </p>
          </div>

          <div className="relative z-[1] flex shrink-0 items-center gap-2 self-start rounded-full border border-white/20 bg-white/10 px-4 py-2.5 text-xs backdrop-blur sm:self-auto">
            <span className="text-emerald-100">System:</span>
            {health.loading ? (
              <span className="font-semibold text-emerald-100">Checking...</span>
            ) : (
              <span
                className={`inline-flex items-center gap-1.5 font-semibold ${
                  health.ok ? 'text-emerald-100' : 'text-white/80'
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    health.ok ? 'bg-emerald-300' : 'bg-white/50'
                  }`}
                />
                {health.label}
              </span>
            )}
          </div>
        </div>

        <div className="relative z-[1] mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-white/15 pt-4">
          <div
            className="flex flex-wrap gap-1.5"
            role="group"
            aria-label="Filter matches by status"
          >
            {STATUS_FILTERS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => handleFilterChange(tab.id)}
                className={`rounded-full px-4 py-2 text-xs font-bold transition-colors ${
                  statusFilter === tab.id
                    ? 'bg-[#f5c76b] text-[#3d2a08]'
                    : 'border border-white/20 bg-white/10 text-white hover:bg-white/20'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <span className="rounded-full border border-white/20 bg-white/10 px-3 py-1.5 text-[11px] font-semibold text-emerald-100">
            {realMatchesState.attribution}
          </span>
        </div>
      </section>

      {/* Logged-in Fan Hub ("Play & Predict") vs Visitor Callout */}
      {isAuthenticated ? (
        <section className="cricket-card relative overflow-hidden p-5 sm:px-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#007A4D]">
                {isFan ? `Play & Predict — ${user.name}` : `Signed In — ${user.name}`}
              </span>
              {isFan ? (
                <div className="mt-1 flex flex-wrap items-center gap-4 text-xs text-slate-700">
                  <span>
                    Points:{' '}
                    <strong className="font-mono text-sm text-[#006B44]">
                      {fanSummary ? fanSummary.total_points : 0} pts
                    </strong>
                  </span>
                  <span>
                    Accuracy:{' '}
                    <strong className="font-mono text-sm text-slate-900">
                      {fanSummary ? fanSummary.accuracy : 0}%
                    </strong>
                  </span>
                  <span>
                    Picks:{' '}
                    <strong className="font-mono text-slate-900">
                      {fanSummary ? fanSummary.correct_predictions : 0}/
                      {fanSummary ? fanSummary.scored_predictions : 0}
                    </strong>
                  </span>
                </div>
              ) : (
                <p className="mt-1 text-xs text-slate-600">
                  Manage fixtures and simulations from the Admin Dashboard or test your cricket knowledge.
                </p>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              {user?.role === 'admin' && (
                <Link
                  to="/admin"
                  className="rounded-full bg-[#087044] px-4 py-2.5 text-xs font-bold text-white shadow-sm transition-transform hover:-translate-y-0.5 hover:bg-[#075c36]"
                >
                  Open Admin Dashboard
                </Link>
              )}
              <Link
                to="/leaderboard"
                className="rounded-full border border-[#cfe2d4] bg-[#f3faf4] px-4 py-2.5 text-xs font-bold text-[#075c36] transition-colors hover:border-[#80c594] hover:bg-[#e4f5e8]"
              >
                Leaderboard
              </Link>
              <Link
                to="/profile"
                className="rounded-full border border-slate-200 bg-white px-4 py-2.5 text-xs font-bold text-slate-700 transition-colors hover:border-[#80c594] hover:bg-[#f3faf4]"
              >
                My Profile
              </Link>
            </div>
          </div>
        </section>
      ) : (
        <section className="cricket-card relative overflow-hidden p-5 sm:px-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#007A4D]">
                Fan Arena • Play &amp; Predict
              </span>
              <p className="mt-0.5 text-xs text-slate-600">
                Sign in to predict upcoming deliveries (+10 pts), compete on the leaderboard, join live match chat, and ask AI insights inside any match.
              </p>
            </div>
            <div className="flex shrink-0 gap-2">
              <Link
                to="/leaderboard"
                className="rounded-full border border-[#cfe2d4] bg-[#f3faf4] px-4 py-2.5 text-xs font-bold text-[#075c36] hover:bg-[#e4f5e8]"
              >
                Leaderboard
              </Link>
              <Link
                to="/login"
                className="rounded-full bg-[#087044] px-4 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-[#075c36]"
              >
                Sign In to Play
              </Link>
            </div>
          </div>
        </section>
      )}

      {/* Real SportScore Matches Section */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold uppercase tracking-wide text-slate-900">
            Live &amp; Today&apos;s Cricket
          </h2>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
            {realMatchesState.lastUpdatedAt && (
              <span>
                Updated {formatMatchTime(realMatchesState.lastUpdatedAt)}
                {realMatchesState.stale ? ' (cached)' : ''}
              </span>
            )}
            <button
              type="button"
              onClick={handleRealRetry}
              className="rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:border-[#007A4D] hover:text-[#007A4D]"
            >
              Refresh
            </button>
          </div>
        </div>

        {realMatchesState.refreshError && (
          <p
            aria-live="polite"
            className="rounded-md border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-900"
          >
            {realMatchesState.refreshError} Showing last successful update.
          </p>
        )}

        {realMatchesState.loading ? (
          <MatchCardSkeleton count={2} />
        ) : realMatchesState.error ? (
          <div
            aria-live="polite"
            className="flex flex-col items-start justify-between gap-3 rounded-lg border border-slate-200 bg-white p-4 text-xs text-slate-700 shadow-xs sm:flex-row sm:items-center"
          >
            <span>{realMatchesState.error}</span>
            <button
              type="button"
              onClick={handleRealRetry}
              className="rounded border border-slate-300 bg-slate-50 px-3 py-1.5 font-semibold text-slate-800 hover:bg-slate-100"
            >
              Refresh Feed
            </button>
          </div>
        ) : realMatchesState.items.length === 0 ? (
          <div className="rounded-lg border border-slate-200 bg-white p-6 text-center text-xs text-slate-500 shadow-xs">
            No {statusFilter === 'all' ? '' : `${statusFilter} `}SportScore cricket matches found.
          </div>
        ) : (
          <div className="space-y-5">
            {featuredLiveMatches.length > 0 && (
              <div className="space-y-2.5">
                <div className="flex items-center gap-2">
                  <span className="h-2 w-2 rounded-full bg-red-600" />
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                    Featured Live Matches ({featuredLiveMatches.length})
                  </h3>
                </div>
                <div className="flex gap-3 overflow-x-auto pb-2">
                  {featuredLiveMatches.map((match) => (
                    <RealMatchCard
                      key={match.slug}
                      match={match}
                      horizontal
                    />
                  ))}
                </div>
              </div>
            )}

            {tournamentSections.map(([competitionName, items]) => (
              <div key={competitionName} className="space-y-2.5">
                <div className="flex items-center justify-between border-b border-slate-200 pb-1.5">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                    {competitionName}
                  </h3>
                  <span className="text-[11px] font-medium text-slate-500">
                    {items.length} {items.length === 1 ? 'match' : 'matches'}
                  </span>
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  {items.map((match) => (
                    <RealMatchCard key={match.slug} match={match} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Local & Simulated Matches Section */}
      <section className="space-y-3 border-t border-slate-200 pt-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-bold uppercase tracking-wide text-slate-900">
              Match Centre (Simulated &amp; Local)
            </h2>
            <span className="rounded border border-slate-300 bg-slate-100 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-700">
              Interactive Simulator
            </span>
          </div>
          <span className="text-xs text-slate-500">
            WebSocket commentary, predictions &amp; fan chat
          </span>
        </div>

        {matchesState.loading ? (
          <MatchCardSkeleton count={2} />
        ) : matchesState.error ? (
          <div
            role="alert"
            className="flex flex-col items-start justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800 sm:flex-row sm:items-center"
          >
            <span>{matchesState.error}</span>
            <button
              type="button"
              onClick={handleRetry}
              className="rounded border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100"
            >
              Retry
            </button>
          </div>
        ) : matchesState.items.length === 0 ? (
          <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500 shadow-xs">
            No {statusFilter === 'all' ? '' : `${statusFilter} `}matches found.
          </div>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {matchesState.items.map((match) => (
              <Link
                key={match.id}
                to={`/matches/${match.id}`}
                className="cricket-card group block p-5"
              >
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="eyebrow min-w-0 truncate text-[#6b8175]">
                    Sim #{match.id} • {match.venue}
                  </span>
                  <span className="shrink-0">
                    {getStatusBadge(match.status, match.status)}
                  </span>
                </div>

                <div className="mt-5 space-y-3">
                  <div className="flex items-center justify-between gap-3">
                    <span className="min-w-0 truncate text-sm font-bold text-slate-900 group-hover:text-[#087044]">
                      {match.team_a}
                    </span>
                    <span className="score-number shrink-0 font-mono text-base text-slate-900">
                      {getTeamScore(match, match.team_a)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <span className="min-w-0 truncate text-sm font-bold text-slate-900 group-hover:text-[#087044]">
                      {match.team_b}
                    </span>
                    <span className="shrink-0 font-mono text-base font-bold tabular-nums text-slate-700">
                      {getTeamScore(match, match.team_b)}
                    </span>
                  </div>
                </div>

                <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-[#e8f0ea] pt-3 text-xs text-slate-500">
                  <span>{match.result || formatMatchTime(match.start_time)}</span>
                  {match.current_innings ? (
                    <span className="font-mono font-medium tabular-nums text-[#007A4D]">
                      Innings {match.current_innings.innings_number} • RR{' '}
                      {Number(match.current_innings.run_rate || 0).toFixed(2)}
                    </span>
                  ) : (
                    <span className="font-bold text-[#087044] group-hover:underline">
                      Open Match Centre &rarr;
                    </span>
                  )}
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
