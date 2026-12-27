import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import Loading from '../components/Loading';
import AskMatchPanel from '../components/match/AskMatchPanel';
import ChatPanel from '../components/match/ChatPanel';
import MatchSummaryPanel from '../components/match/MatchSummaryPanel';
import NextDeliveryPredictionPanel from '../components/match/NextDeliveryPredictionPanel';
import PredictionsPanel from '../components/match/PredictionsPanel';
import ScorecardPanel from '../components/match/ScorecardPanel';
import {
  buildMatchWebSocketUrl,
  fetchMatchBalls,
  fetchMatchDetail,
} from '../services/api';

const TABS = [
  { id: 'commentary', label: 'Commentary' },
  { id: 'scorecard', label: 'Scorecard' },
  { id: 'summary', label: 'AI Match Summary' },
  { id: 'ask', label: 'Ask the Match' },
  { id: 'predictions', label: 'Predictions & Leaderboard' },
  { id: 'chat', label: 'Live Chat' },
];

const WS_BADGE_STYLES = {
  connected: {
    dot: 'bg-[#007A4D]',
    text: 'text-[#007A4D]',
    label: 'Live Connected',
  },
  connecting: {
    dot: 'bg-slate-400',
    text: 'text-slate-600',
    label: 'Connecting...',
  },
  reconnecting: {
    dot: 'bg-slate-400',
    text: 'text-slate-600',
    label: 'Reconnecting...',
  },
  disconnected: {
    dot: 'bg-slate-400',
    text: 'text-slate-600',
    label: 'Disconnected',
  },
};

function getDeliveryMatchSequence(delivery) {
  if (typeof delivery?.match_sequence === 'number') {
    return delivery.match_sequence;
  }
  if (typeof delivery?.sequence_number === 'number') {
    return delivery.sequence_number;
  }
  return 0;
}

function getMaxMatchSequence(deliveries) {
  let maxSeq = 0;
  for (const delivery of deliveries) {
    const seq = getDeliveryMatchSequence(delivery);
    if (seq > maxSeq) {
      maxSeq = seq;
    }
  }
  return maxSeq;
}

function mergeDeliveries(existing, incoming) {
  const byId = new Map();
  for (const item of existing) {
    byId.set(item.id, item);
  }
  for (const item of incoming) {
    const prev = byId.get(item.id);
    byId.set(item.id, prev ? { ...prev, ...item } : item);
  }
  return Array.from(byId.values()).sort((a, b) => {
    if (
      typeof a.match_sequence === 'number' &&
      typeof b.match_sequence === 'number' &&
      a.match_sequence !== b.match_sequence
    ) {
      return a.match_sequence - b.match_sequence;
    }
    if (a.innings_number !== b.innings_number) {
      return a.innings_number - b.innings_number;
    }
    if (a.sequence_number !== b.sequence_number) {
      return a.sequence_number - b.sequence_number;
    }
    return a.id - b.id;
  });
}

function applyScoreboardUpdate(prevMatch, scoreboard) {
  if (!prevMatch || !scoreboard) return prevMatch;

  const updatedInnings = {
    id: scoreboard.innings_id,
    match: scoreboard.match_id,
    innings_number: scoreboard.innings_number,
    batting_team: scoreboard.batting_team,
    bowling_team: scoreboard.bowling_team,
    total_runs: scoreboard.total_runs,
    wickets: scoreboard.wickets,
    legal_balls: scoreboard.legal_balls,
    overs: scoreboard.overs,
    run_rate: scoreboard.run_rate,
  };

  const existingInnings = Array.isArray(prevMatch.innings)
    ? prevMatch.innings
    : [];
  const foundIdx = existingInnings.findIndex(
    (inn) => inn.id === updatedInnings.id
  );
  const nextInnings =
    foundIdx >= 0
      ? existingInnings.map((inn, idx) =>
          idx === foundIdx ? updatedInnings : inn
        )
      : [...existingInnings, updatedInnings].sort(
          (a, b) => a.innings_number - b.innings_number
        );

  return {
    ...prevMatch,
    status: scoreboard.status || prevMatch.status,
    current_innings: updatedInnings,
    innings: nextInnings,
  };
}

function formatDateTime(isoString) {
  if (!isoString) return '';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

function formatWicketDetails(details) {
  if (!details) return 'Wicket';
  if (typeof details === 'string') return details;
  if (typeof details === 'object') {
    const parts = [details.kind, details.player_out].filter(Boolean);
    return parts.length > 0 ? parts.join(' • ') : 'Wicket';
  }
  return 'Wicket';
}

function getDeliveryBadge(delivery) {
  if (delivery.is_wicket) {
    return {
      label: 'W',
      className: 'bg-red-600 text-white border-red-600',
    };
  }
  if (delivery.extra_type === 'wide') {
    return {
      label: `${delivery.runs + delivery.extras}WD`,
      className: 'bg-slate-100 text-slate-800 border-slate-300',
    };
  }
  if (delivery.extra_type === 'no_ball') {
    return {
      label: `${delivery.runs + delivery.extras}NB`,
      className: 'bg-slate-100 text-slate-800 border-slate-300',
    };
  }
  if (delivery.extra_type === 'bye' || delivery.extra_type === 'leg_bye') {
    const short = delivery.extra_type === 'bye' ? 'B' : 'LB';
    return {
      label: `${delivery.runs + delivery.extras}${short}`,
      className: 'bg-slate-100 text-slate-800 border-slate-300',
    };
  }
  if (delivery.runs === 6 || delivery.runs === 4) {
    return {
      label: String(delivery.runs),
      className: 'bg-[#007A4D] text-white border-[#007A4D]',
    };
  }
  return {
    label: String(delivery.runs + delivery.extras),
    className: 'bg-white text-slate-800 border-slate-300',
  };
}

export default function MatchDetailsPage() {
  const { matchId } = useParams();

  const [match, setMatch] = useState(null);
  const [deliveries, setDeliveries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const [wsReconnectKey, setWsReconnectKey] = useState(0);
  const [wsStatus, setWsStatus] = useState('connecting');
  const [activeTab, setActiveTab] = useState('commentary');
  const [inningsFilter, setInningsFilter] = useState('all');
  const [overRefreshToken, setOverRefreshToken] = useState(0);
  const [ballRefreshToken, setBallRefreshToken] = useState(0);

  const lastSeqRef = useRef(0);
  const reconnectTimerRef = useRef(null);
  const reconnectAttemptRef = useRef(0);
  const socketRef = useRef(null);
  const commentaryRefreshStateRef = useRef({ lastMaxId: 0, attempts: 0 });

  useEffect(() => {
    const controller = new AbortController();

    Promise.all([
      fetchMatchDetail(matchId, controller.signal),
      fetchMatchBalls(matchId, { since: 0, signal: controller.signal }),
    ])
      .then(([matchData, ballsData]) => {
        const initialBalls = Array.isArray(ballsData) ? ballsData : [];
        const merged = mergeDeliveries([], initialBalls);
        lastSeqRef.current = getMaxMatchSequence(merged);
        commentaryRefreshStateRef.current = {
          lastMaxId: merged.length > 0 ? merged[merged.length - 1].id : 0,
          attempts: 0,
        };

        setMatch(matchData);
        setDeliveries(merged);
        setError('');
        setLoading(false);
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setError(
          err.status === 404
            ? 'Match not found.'
            : err.message || 'Failed to load match details.'
        );
        setLoading(false);
      });

    return () => controller.abort();
  }, [matchId, reloadKey]);

  useEffect(() => {
    const activeMatchId = match?.id;
    const isCompleted = match?.status === 'completed';
    if (!activeMatchId || isCompleted) return undefined;

    let disposed = false;

    function openSocket() {
      if (disposed) return;

      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }

      if (socketRef.current) {
        socketRef.current.onclose = null;
        socketRef.current.close();
      }

      const ws = new WebSocket(
        buildMatchWebSocketUrl(activeMatchId, lastSeqRef.current)
      );
      socketRef.current = ws;

      ws.onopen = () => {
        reconnectAttemptRef.current = 0;
        setWsStatus('connected');
      };

      ws.onmessage = (messageEvent) => {
        let eventData;
        try {
          eventData = JSON.parse(messageEvent.data);
        } catch {
          return;
        }

        if (eventData?.type === 'commentary' && eventData.delivery_id) {
          setDeliveries((prev) =>
            prev.map((d) =>
              d.id === eventData.delivery_id
                ? {
                    ...d,
                    commentary:
                      typeof eventData.commentary === 'string'
                        ? eventData.commentary
                        : d.commentary,
                    commentary_status:
                      eventData.commentary_status || d.commentary_status,
                  }
                : d
            )
          );
          return;
        }

        if (eventData?.type === 'match_status') {
          setMatch((prev) => {
            if (!prev) return prev;
            const updated = eventData.scoreboard
              ? applyScoreboardUpdate(prev, eventData.scoreboard)
              : prev;
            const nextStatus = eventData.status || updated.status;
            const nextResult =
              typeof eventData.result === 'string' && eventData.result
                ? eventData.result
                : updated.result;
            if (
              prev === updated &&
              prev.status === nextStatus &&
              prev.result === nextResult
            ) {
              return prev;
            }
            return {
              ...updated,
              status: nextStatus,
              result: nextResult,
            };
          });
          setBallRefreshToken((prev) => prev + 1);
          return;
        }

        if (eventData?.type !== 'ball' || !eventData.delivery) {
          return;
        }

        const eventSeq =
          typeof eventData.seq === 'number'
            ? eventData.seq
            : getDeliveryMatchSequence(eventData.delivery);
        if (eventSeq > 0) {
          lastSeqRef.current = Math.max(lastSeqRef.current, eventSeq);
        }

        const normalizedDelivery =
          typeof eventData.delivery.match_sequence === 'number' || eventSeq <= 0
            ? eventData.delivery
            : { ...eventData.delivery, match_sequence: eventSeq };

        setDeliveries((prev) => mergeDeliveries(prev, [normalizedDelivery]));
        setBallRefreshToken((prev) => prev + 1);

        if (eventData.scoreboard) {
          setMatch((prev) => applyScoreboardUpdate(prev, eventData.scoreboard));
          const legalBalls = eventData.scoreboard.legal_balls;
          if (
            eventData.delivery.is_legal_delivery &&
            typeof legalBalls === 'number' &&
            legalBalls > 0 &&
            legalBalls % 6 === 0
          ) {
            setOverRefreshToken((prev) => prev + 1);
          }
        }
      };

      ws.onerror = () => {
        // Browser fires onclose immediately after onerror.
      };

      ws.onclose = () => {
        if (disposed || socketRef.current !== ws) return;
        setWsStatus('disconnected');

        const delayMs = Math.min(1000 * 2 ** reconnectAttemptRef.current, 8000);
        reconnectAttemptRef.current += 1;

        reconnectTimerRef.current = setTimeout(() => {
          if (disposed) return;
          setWsStatus('reconnecting');
          openSocket();
        }, delayMs);
      };
    }

    reconnectAttemptRef.current = 0;
    openSocket();

    return () => {
      disposed = true;
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (socketRef.current) {
        const currentSocket = socketRef.current;
        socketRef.current = null;
        currentSocket.onclose = null;
        currentSocket.close();
      }
    };
  }, [match?.id, match?.status, wsReconnectKey]);

  function handleRetryLoad() {
    setLoading(true);
    setError('');
    setReloadKey((prev) => prev + 1);
  }

  function handleManualReconnect() {
    reconnectAttemptRef.current = 0;
    setWsStatus('reconnecting');
    setWsReconnectKey((prev) => prev + 1);
  }

  // Refresh deliveries briefly only when a newly arrived ball has pending/missing commentary.
  useEffect(() => {
    if (!match?.id || deliveries.length === 0) return undefined;

    const latestDelivery = deliveries[deliveries.length - 1];
    const hasPendingCommentary = deliveries.some(
      (d) =>
        d.commentary_status === 'pending' ||
        (!d.commentary?.trim() && !d.commentary_status)
    );
    if (!hasPendingCommentary) return undefined;

    if (latestDelivery.id !== commentaryRefreshStateRef.current.lastMaxId) {
      commentaryRefreshStateRef.current = {
        lastMaxId: latestDelivery.id,
        attempts: 0,
      };
    }

    if (commentaryRefreshStateRef.current.attempts >= 3) {
      return undefined;
    }

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      commentaryRefreshStateRef.current.attempts += 1;
      try {
        const refreshed = await fetchMatchBalls(match.id, {
          since: 0,
          signal: controller.signal,
        });
        if (Array.isArray(refreshed)) {
          lastSeqRef.current = Math.max(
            lastSeqRef.current,
            getMaxMatchSequence(refreshed)
          );
          setDeliveries((prev) => mergeDeliveries(prev, refreshed));
        }
      } catch {
        // Non-fatal; commentary refresh will not disrupt live feed.
      }
    }, 2000);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [match?.id, deliveries]);

  const orderedFeed = useMemo(() => {
    const filtered =
      inningsFilter === 'all'
        ? deliveries
        : deliveries.filter(
            (d) => String(d.innings_number) === String(inningsFilter)
          );
    return [...filtered].reverse();
  }, [deliveries, inningsFilter]);

  if (loading) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white shadow-xs">
        <Loading label="Loading match centre..." />
      </div>
    );
  }

  if (error || !match) {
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
          <span>{error || 'Unable to load match.'}</span>
          <button
            type="button"
            onClick={handleRetryLoad}
            className="rounded border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  const wsBadge = WS_BADGE_STYLES[wsStatus] || WS_BADGE_STYLES.disconnected;
  const inningsList = Array.isArray(match.innings) ? match.innings : [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-slate-600">
        <Link
          to="/"
          className="font-semibold text-slate-600 hover:text-[#007A4D]"
        >
          &larr; Back to Match Centre
        </Link>

        <div className="flex flex-wrap items-center gap-3">
          {match.status === 'completed' ? (
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-600">
              <span className="h-2 w-2 rounded-full bg-slate-400" />
              Final Scoreboard
            </span>
          ) : (
            <>
              <span
                className={`inline-flex items-center gap-1.5 font-semibold ${wsBadge.text}`}
              >
                <span className={`h-2 w-2 rounded-full ${wsBadge.dot}`} />
                {wsBadge.label}
              </span>
              {(wsStatus === 'disconnected' || wsStatus === 'reconnecting') && (
                <button
                  type="button"
                  onClick={handleManualReconnect}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:border-[#007A4D] hover:text-[#007A4D]"
                >
                  Reconnect
                </button>
              )}
            </>
          )}
          <span className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] font-medium text-slate-600">
            Simulated Match #{match.id}
          </span>
        </div>
      </div>

      {/* Main Broadcast Scoreboard Card */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-medium text-slate-500">
            {match.venue} • {formatDateTime(match.start_time)}
          </span>
          {match.status === 'live' ? (
            <span className="inline-flex items-center gap-1.5 rounded border border-red-200 bg-red-50 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-red-600">
              <span className="h-1.5 w-1.5 rounded-full bg-red-600" />
              LIVE
            </span>
          ) : (
            <span className="rounded border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-slate-700">
              {match.status}
            </span>
          )}
        </div>

        <h1 className="mt-2.5 text-xl font-bold text-slate-900 sm:text-2xl">
          {match.team_a} vs {match.team_b}
        </h1>

        {match.result && (
          <p className="mt-2 inline-block rounded bg-[#E6F4EE] px-2.5 py-1 text-xs font-semibold text-[#006B44]">
            {match.result}
          </p>
        )}

        {inningsList.length === 0 ? (
          <div className="mt-4 rounded-md border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
            Innings have not started yet.
          </div>
        ) : (
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {inningsList.map((inn) => {
              const isCurrent = match.current_innings?.id === inn.id;
              return (
                <div
                  key={inn.id}
                  className={`rounded-md border p-4 ${
                    isCurrent
                      ? 'border-[#007A4D]/50 bg-[#E6F4EE]/40'
                      : 'border-slate-200 bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-700">
                      Innings {inn.innings_number} • {inn.batting_team}
                    </span>
                    {isCurrent && match.status === 'live' && (
                      <span className="rounded bg-[#007A4D] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
                        Batting
                      </span>
                    )}
                  </div>
                  <div className="mt-2 flex items-baseline justify-between gap-3">
                    <span className="font-mono text-2xl font-bold tabular-nums text-slate-900">
                      {inn.total_runs}/{inn.wickets}
                    </span>
                    <span className="font-mono text-xs font-semibold tabular-nums text-slate-600">
                      {inn.overs} ov • RR {Number(inn.run_rate || 0).toFixed(2)}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    vs {inn.bowling_team}
                  </p>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Two Visible Core Sections: Match Centre Commentary & Predict the Next Delivery */}
      <div className="grid items-start gap-5 lg:grid-cols-12">
        {/* Match Centre Tabs */}
        <section className="rounded-lg border border-slate-200 bg-white shadow-xs lg:col-span-7">
        <div
          className="flex overflow-x-auto border-b border-slate-200 px-3"
          role="tablist"
          aria-label="Match centre sections"
        >
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`shrink-0 border-b-2 px-4 py-3 text-sm font-semibold transition-colors ${
                activeTab === tab.id
                  ? 'border-[#007A4D] text-[#007A4D]'
                  : 'border-transparent text-slate-600 hover:text-slate-900'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {activeTab === 'commentary' && (
          <>
            <div className="flex flex-col gap-3 border-b border-slate-200 bg-slate-50/70 px-5 py-3.5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-sm font-bold uppercase tracking-wide text-slate-900">
                  Ball-by-Ball Commentary
                </h2>
                <p className="text-xs text-slate-500">
                  {deliveries.length}{' '}
                  {deliveries.length === 1 ? 'delivery' : 'deliveries'} recorded
                </p>
              </div>

              {inningsList.length > 1 && (
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => setInningsFilter('all')}
                    className={`rounded px-2.5 py-1 text-xs font-semibold transition-colors ${
                      inningsFilter === 'all'
                        ? 'bg-[#007A4D] text-white'
                        : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    All Innings
                  </button>
                  {inningsList.map((inn) => (
                    <button
                      key={inn.id}
                      type="button"
                      onClick={() => setInningsFilter(String(inn.innings_number))}
                      className={`rounded px-2.5 py-1 text-xs font-semibold transition-colors ${
                        inningsFilter === String(inn.innings_number)
                          ? 'bg-[#007A4D] text-white'
                          : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                      }`}
                    >
                      Inn {inn.innings_number}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {orderedFeed.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">
                No deliveries recorded yet. Live balls will appear here automatically.
              </div>
            ) : (
              <ul className="divide-y divide-slate-200">
                {orderedFeed.map((delivery) => {
                  const badge = getDeliveryBadge(delivery);
                  const totalDeliveryRuns = delivery.runs + delivery.extras;
                  return (
                    <li
                      key={delivery.id}
                      className="flex flex-col gap-3 px-5 py-3.5 hover:bg-slate-50/70 sm:flex-row sm:items-start"
                    >
                      <div className="flex items-center gap-3 sm:w-32 sm:shrink-0">
                        <span
                          className={`inline-flex h-8 min-w-10 items-center justify-center rounded border px-2 font-mono text-xs font-bold tabular-nums ${badge.className}`}
                        >
                          {badge.label}
                        </span>
                        <div className="text-xs">
                          <span className="block font-mono font-bold tabular-nums text-slate-900">
                            {delivery.over_number}.{delivery.ball_number}
                          </span>
                          <span className="block text-[11px] text-slate-500">
                            Inn {delivery.innings_number}
                          </span>
                        </div>
                      </div>

                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                          {(delivery.bowler || delivery.batsman) && (
                            <span className="font-semibold text-slate-900">
                              {delivery.bowler && delivery.batsman
                                ? `${delivery.bowler} to ${delivery.batsman}`
                                : delivery.bowler
                                  ? `Bowler: ${delivery.bowler}`
                                  : `Batsman: ${delivery.batsman}`}
                            </span>
                          )}
                          <span className="font-semibold text-slate-800">
                            {totalDeliveryRuns}{' '}
                            {totalDeliveryRuns === 1 ? 'run' : 'runs'}
                          </span>
                          {delivery.extra_type !== 'none' && (
                            <span className="rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                              {delivery.extra_type.replace('_', ' ')} (+
                              {delivery.extras})
                            </span>
                          )}
                          {delivery.is_wicket && (
                            <span className="rounded bg-red-50 px-2 py-0.5 text-[11px] font-bold text-red-700">
                              {formatWicketDetails(delivery.wicket_details)}
                            </span>
                          )}
                        </div>

                        {delivery.commentary?.trim() ? (
                          <p className="break-words text-sm text-slate-700">
                            {delivery.commentary}
                          </p>
                        ) : delivery.commentary_status === 'pending' ? (
                          <p className="inline-flex items-center gap-2 text-xs font-medium text-[#007A4D]">
                            <span className="h-3 w-3 rounded-full border-2 border-slate-200 border-t-[#007A4D] animate-spin" />
                            Generating AI commentary...
                          </p>
                        ) : delivery.commentary_status === 'failed' ? (
                          <p className="text-xs italic text-slate-500">
                            Live delivery recorded (AI commentary unavailable).
                          </p>
                        ) : (
                          <p className="text-sm text-slate-600">
                            Live delivery recorded.
                          </p>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        )}

        {activeTab === 'scorecard' && (
          <div className="p-5">
            <ScorecardPanel
              inningsSummaries={inningsList}
              deliveries={deliveries}
            />
          </div>
        )}

        {activeTab === 'summary' && (
          <div className="p-5">
            <MatchSummaryPanel
              key={match.id}
              matchId={match.id}
              deliveryCount={deliveries.length}
            />
          </div>
        )}

        {activeTab === 'predictions' && (
          <div className="p-5">
            <PredictionsPanel
              key={match.id}
              match={match}
              deliveries={deliveries}
              overRefreshToken={overRefreshToken}
              ballRefreshToken={ballRefreshToken}
            />
          </div>
        )}

        {activeTab === 'chat' && (
          <div className="p-5">
            <ChatPanel key={match.id} matchId={match.id} />
          </div>
        )}

        {activeTab === 'ask' && (
          <div className="p-5">
            <AskMatchPanel key={match.id} matchId={match.id} />
          </div>
        )}
      </section>

        <div className="lg:col-span-5">
          <NextDeliveryPredictionPanel
            key={match.id}
            match={match}
            deliveries={deliveries}
            ballRefreshToken={ballRefreshToken}
          />
        </div>
      </div>
    </div>
  );
}
