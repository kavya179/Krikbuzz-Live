import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import Loading from '../components/Loading';
import {
  createMatch,
  createMatchInnings,
  fetchMatchDetail,
  fetchMatches,
  recordMatchBall,
  simulateMatch,
} from '../services/api';

function formatApiError(err, fallback) {
  if (err?.status === 401) {
    return 'Authentication required (401). Please log in again.';
  }
  if (err?.status === 403) {
    return 'Forbidden (403): Admin privileges are required for this action.';
  }
  if (err?.status === 404) {
    return 'Not found (404): Selected match could not be found.';
  }
  if (err?.status === 409) {
    return (
      err.message ||
      'Conflict (409): Simulation is already running or match is completed.'
    );
  }
  return err?.message || fallback;
}

function getDefaultStartTimeLocal() {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function AdminDashboardPage() {
  const [matchesState, setMatchesState] = useState({
    loading: true,
    error: '',
    items: [],
  });
  const [selectedMatchId, setSelectedMatchId] = useState(null);
  const [detailState, setDetailState] = useState({
    loading: false,
    error: '',
    match: null,
  });
  const [refreshKey, setRefreshKey] = useState(0);

  const [matchForm, setMatchForm] = useState(() => ({
    team_a: '',
    team_b: '',
    venue: '',
    status: 'upcoming',
    start_time: getDefaultStartTimeLocal(),
  }));
  const [creatingMatch, setCreatingMatch] = useState(false);
  const [createMatchError, setCreateMatchError] = useState('');
  const [createMatchSuccess, setCreateMatchSuccess] = useState('');

  const [battingTeam, setBattingTeam] = useState('');
  const [inningsNumber, setInningsNumber] = useState('');
  const [creatingInnings, setCreatingInnings] = useState(false);
  const [inningsError, setInningsError] = useState('');
  const [inningsSuccess, setInningsSuccess] = useState('');

  const [oversPerInnings, setOversPerInnings] = useState(2);
  const [simSeed, setSimSeed] = useState('');
  const [simulating, setSimulating] = useState(false);
  const [simError, setSimError] = useState('');
  const [simResult, setSimResult] = useState(null);
  const simInFlightRef = useRef(false);

  const [ballPreset, setBallPreset] = useState('dot');
  const [ballBatsman, setBallBatsman] = useState('');
  const [ballBowler, setBallBowler] = useState('');
  const [ballCommentary, setBallCommentary] = useState('');
  const [recordingBall, setRecordingBall] = useState(false);
  const [ballError, setBallError] = useState('');
  const [ballSuccess, setBallSuccess] = useState('');

  useEffect(() => {
    const controller = new AbortController();

    fetchMatches({ signal: controller.signal })
      .then((data) => {
        const list = Array.isArray(data) ? data : [];
        setMatchesState({ loading: false, error: '', items: list });
        setSelectedMatchId((prev) => {
          if (prev && list.some((m) => m.id === prev)) return prev;
          return list[0]?.id ?? null;
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setMatchesState({
          loading: false,
          error: formatApiError(err, 'Failed to load matches.'),
          items: [],
        });
      });

    return () => controller.abort();
  }, [refreshKey]);

  useEffect(() => {
    if (!selectedMatchId) return undefined;
    const controller = new AbortController();

    fetchMatchDetail(selectedMatchId, controller.signal)
      .then((data) => {
        setDetailState({ loading: false, error: '', match: data });
        const existingInnings = Array.isArray(data.innings) ? data.innings : [];
        const defaultBatting =
          existingInnings.length === 1
            ? existingInnings[0].bowling_team
            : data.team_a;
        setBattingTeam(defaultBatting || data.team_a);
        setInningsNumber(String(existingInnings.length + 1));
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setDetailState({
          loading: false,
          error: formatApiError(err, 'Failed to load match details.'),
          match: null,
        });
      });

    return () => controller.abort();
  }, [selectedMatchId, refreshKey]);

  function handleSelectMatch(matchId) {
    setSelectedMatchId(matchId);
    setDetailState((prev) => ({ ...prev, loading: true, error: '' }));
    setInningsError('');
    setInningsSuccess('');
    setSimError('');
    setSimResult(null);
    setBallError('');
    setBallSuccess('');
  }

  async function handleCreateMatch(event) {
    event.preventDefault();
    setCreateMatchError('');
    setCreateMatchSuccess('');

    const teamA = matchForm.team_a.trim();
    const teamB = matchForm.team_b.trim();
    const venue = matchForm.venue.trim();
    if (!teamA || !teamB || !venue || !matchForm.start_time) {
      setCreateMatchError('All match fields are required.');
      return;
    }

    const parsedDate = new Date(matchForm.start_time);
    if (Number.isNaN(parsedDate.getTime())) {
      setCreateMatchError('Please enter a valid start date and time.');
      return;
    }

    setCreatingMatch(true);
    try {
      const created = await createMatch({
        team_a: teamA,
        team_b: teamB,
        venue,
        status: matchForm.status,
        start_time: parsedDate.toISOString(),
      });
      setCreateMatchSuccess(
        `Created Match #${created.id}: ${created.team_a} vs ${created.team_b}.`
      );
      setMatchForm({
        team_a: '',
        team_b: '',
        venue: '',
        status: 'upcoming',
        start_time: getDefaultStartTimeLocal(),
      });
      setSelectedMatchId(created.id);
      setDetailState({ loading: false, error: '', match: created });
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setCreateMatchError(formatApiError(err, 'Could not create match.'));
    } finally {
      setCreatingMatch(false);
    }
  }

  async function handleStartInnings(event) {
    event.preventDefault();
    const activeMatch = detailState.match;
    if (!activeMatch) return;

    const chosenBatting = battingTeam || activeMatch.team_a;
    const chosenBowling =
      chosenBatting === activeMatch.team_a
        ? activeMatch.team_b
        : activeMatch.team_a;

    setCreatingInnings(true);
    setInningsError('');
    setInningsSuccess('');

    try {
      const created = await createMatchInnings(activeMatch.id, {
        batting_team: chosenBatting,
        bowling_team: chosenBowling,
        innings_number: inningsNumber,
      });
      setInningsSuccess(
        `Started Innings ${created.innings_number}: ${created.batting_team} batting.`
      );
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setInningsError(formatApiError(err, 'Could not start innings.'));
    } finally {
      setCreatingInnings(false);
    }
  }

  async function handleSimulate(event) {
    event.preventDefault();
    const activeMatch = detailState.match;
    if (!activeMatch || simInFlightRef.current || simulating) return;

    simInFlightRef.current = true;
    setSimulating(true);
    setSimError('');
    setSimResult(null);

    try {
      const summary = await simulateMatch(activeMatch.id, {
        overs_per_innings: oversPerInnings,
        seed: simSeed.trim() === '' ? null : simSeed.trim(),
      });
      setSimResult(summary);
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setSimError(formatApiError(err, 'Match simulation failed.'));
      if (err?.status === 404 || err?.status === 409) {
        setRefreshKey((k) => k + 1);
      }
    } finally {
      simInFlightRef.current = false;
      setSimulating(false);
    }
  }

  async function handleRecordBall(event) {
    event.preventDefault();
    const activeMatch = detailState.match;
    if (!activeMatch || recordingBall) return;

    const presets = {
      dot: { runs: 0, extra_type: 'none', is_wicket: false },
      '1': { runs: 1, extra_type: 'none', is_wicket: false },
      '2': { runs: 2, extra_type: 'none', is_wicket: false },
      '3': { runs: 3, extra_type: 'none', is_wicket: false },
      '4': { runs: 4, extra_type: 'none', is_wicket: false },
      '6': { runs: 6, extra_type: 'none', is_wicket: false },
      wide: { runs: 0, extras: 1, extra_type: 'wide', is_wicket: false },
      no_ball: { runs: 0, extras: 1, extra_type: 'no_ball', is_wicket: false },
      wicket: { runs: 0, extra_type: 'none', is_wicket: true },
    };
    const chosen = presets[ballPreset] || presets.dot;

    setRecordingBall(true);
    setBallError('');
    setBallSuccess('');
    try {
      const resp = await recordMatchBall(activeMatch.id, {
        ...chosen,
        batsman: ballBatsman,
        bowler: ballBowler,
        commentary: ballCommentary,
      });
      const d = resp?.delivery;
      setBallSuccess(
        d
          ? `Recorded Inn ${d.innings_number} (${d.over_number}.${d.ball_number}) — live scoreboard & predictions updated.`
          : 'Live delivery recorded.'
      );
      setBallCommentary('');
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setBallError(formatApiError(err, 'Could not record delivery.'));
    } finally {
      setRecordingBall(false);
    }
  }

  const activeMatch = detailState.match;
  const activeInningsList = Array.isArray(activeMatch?.innings)
    ? activeMatch.innings
    : [];

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <span className="inline-block rounded border border-[#B7E1CD] bg-[#E6F4EE] px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider text-[#006B44]">
              Admin Controls • Simulated Fixtures
            </span>
            <h1 className="mt-2 text-2xl font-bold text-slate-900">
              Admin Match Dashboard
            </h1>
            <p className="mt-0.5 text-sm text-slate-600">
              Create simulated fixtures, manage innings setup, and run ball-by-ball simulations.
            </p>
          </div>
          <Link
            to="/"
            className="rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition-colors hover:border-[#007A4D] hover:text-[#007A4D]"
          >
            View Match Centre
          </Link>
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left Rail: Create Match + Fixture Directory */}
        <div className="space-y-6 lg:col-span-5">
          <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="border-b border-slate-100 pb-3 text-sm font-bold uppercase tracking-wide text-slate-900">
              Create Match
            </h2>
            <form onSubmit={handleCreateMatch} className="mt-4 space-y-3.5">
              {createMatchError && (
                <p
                  role="alert"
                  className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
                >
                  {createMatchError}
                </p>
              )}
              {createMatchSuccess && (
                <p
                  role="status"
                  className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3 text-xs font-medium text-[#005C3A]"
                >
                  {createMatchSuccess}
                </p>
              )}

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="admin-team-a"
                    className="block text-xs font-semibold text-slate-700"
                  >
                    Team A
                  </label>
                  <input
                    id="admin-team-a"
                    type="text"
                    required
                    value={matchForm.team_a}
                    onChange={(e) =>
                      setMatchForm((prev) => ({
                        ...prev,
                        team_a: e.target.value,
                      }))
                    }
                    placeholder="India"
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                  />
                </div>
                <div>
                  <label
                    htmlFor="admin-team-b"
                    className="block text-xs font-semibold text-slate-700"
                  >
                    Team B
                  </label>
                  <input
                    id="admin-team-b"
                    type="text"
                    required
                    value={matchForm.team_b}
                    onChange={(e) =>
                      setMatchForm((prev) => ({
                        ...prev,
                        team_b: e.target.value,
                      }))
                    }
                    placeholder="Australia"
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="admin-venue"
                  className="block text-xs font-semibold text-slate-700"
                >
                  Venue
                </label>
                <input
                  id="admin-venue"
                  type="text"
                  required
                  value={matchForm.venue}
                  onChange={(e) =>
                    setMatchForm((prev) => ({ ...prev, venue: e.target.value }))
                  }
                  placeholder="Wankhede Stadium"
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                />
              </div>

              <div className="grid gap-3">
                <div>
                  <label
                    htmlFor="admin-start-time"
                    className="block text-xs font-semibold text-slate-700"
                  >
                    Start Time
                  </label>
                  <input
                    id="admin-start-time"
                    type="datetime-local"
                    required
                    value={matchForm.start_time}
                    onChange={(e) =>
                      setMatchForm((prev) => ({
                        ...prev,
                        start_time: e.target.value,
                      }))
                    }
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                  />
                </div>
                <div>
                  <label
                    htmlFor="admin-status"
                    className="block text-xs font-semibold text-slate-700"
                  >
                    Initial Status
                  </label>
                  <select
                    id="admin-status"
                    value={matchForm.status}
                    onChange={(e) =>
                      setMatchForm((prev) => ({
                        ...prev,
                        status: e.target.value,
                      }))
                    }
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                  >
                    <option value="upcoming">Upcoming</option>
                    <option value="live">Live</option>
                  </select>
                </div>
              </div>

              <button
                type="submit"
                disabled={creatingMatch}
                className="w-full rounded-md bg-[#007A4D] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {creatingMatch ? 'Creating Match...' : 'Create Match'}
              </button>
            </form>
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="border-b border-slate-100 pb-3 text-sm font-bold uppercase tracking-wide text-slate-900">
              Select Match
            </h2>
            {matchesState.loading ? (
              <Loading label="Loading matches..." />
            ) : matchesState.error ? (
              <p role="alert" className="mt-3 text-xs font-medium text-red-700">
                {matchesState.error}
              </p>
            ) : matchesState.items.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No matches found. Create one above to get started.
              </p>
            ) : (
              <ul className="mt-3 space-y-2">
                {matchesState.items.map((m) => (
                  <li key={m.id}>
                    <button
                      type="button"
                      onClick={() => handleSelectMatch(m.id)}
                      className={`w-full rounded-md border px-3.5 py-2.5 text-left text-xs transition-colors ${
                        selectedMatchId === m.id
                          ? 'border-[#007A4D] bg-[#E6F4EE]/60 text-slate-900'
                          : 'border-slate-200 bg-slate-50/70 text-slate-700 hover:border-slate-300 hover:bg-slate-100/70'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="min-w-0 truncate font-bold text-slate-900">
                          #{m.id} • {m.team_a} vs {m.team_b}
                        </span>
                        <span
                          className={`shrink-0 rounded px-2 py-0.5 text-[10px] font-bold uppercase ${
                            m.status === 'live'
                              ? 'border border-red-200 bg-red-50 text-red-600'
                              : 'border border-slate-200 bg-white text-slate-700'
                          }`}
                        >
                          {m.status}
                        </span>
                      </div>
                      <p className="mt-1 truncate text-[11px] text-slate-500">
                        {m.venue}
                      </p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        {/* Right Workspace: Selected Match Operations */}
        <div className="space-y-6 lg:col-span-7">
          {!selectedMatchId ? (
            <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500 shadow-xs">
              Select or create a match to manage innings and simulation.
            </div>
          ) : detailState.loading ? (
            <div className="rounded-lg border border-slate-200 bg-white shadow-xs">
              <Loading label="Loading match controls..." />
            </div>
          ) : detailState.error || !activeMatch ? (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-5 text-sm font-medium text-red-800"
            >
              {detailState.error || 'Could not load selected match.'}
            </div>
          ) : (
            <>
              <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900">
                      {activeMatch.team_a} vs {activeMatch.team_b}
                    </h2>
                    <p className="text-xs text-slate-500">
                      Match #{activeMatch.id} • {activeMatch.venue} •{' '}
                      <span
                        className={`font-bold uppercase ${
                          activeMatch.status === 'live'
                            ? 'text-red-600'
                            : 'text-[#007A4D]'
                        }`}
                      >
                        {activeMatch.status}
                      </span>
                    </p>
                  </div>
                  <Link
                    to={`/matches/${activeMatch.id}`}
                    className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:border-[#007A4D] hover:text-[#007A4D]"
                  >
                    Open Match &rarr;
                  </Link>
                </div>

                {activeInningsList.length === 0 ? (
                  <p className="mt-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                    No innings started yet.
                  </p>
                ) : (
                  <div className="mt-4 grid gap-3 sm:grid-cols-2">
                    {activeInningsList.map((inn) => (
                      <div
                        key={inn.id}
                        className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs"
                      >
                        <div className="flex items-center justify-between font-medium text-slate-600">
                          <span>
                            Inn {inn.innings_number} • {inn.batting_team}
                          </span>
                          <span>vs {inn.bowling_team}</span>
                        </div>
                        <div className="mt-1.5 flex items-baseline justify-between">
                          <span className="font-mono text-lg font-bold tabular-nums text-slate-900">
                            {inn.total_runs}/{inn.wickets}
                          </span>
                          <span className="font-mono tabular-nums text-slate-600">
                            {inn.overs} ov • RR{' '}
                            {Number(inn.run_rate || 0).toFixed(2)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
                <h3 className="border-b border-slate-100 pb-3 text-sm font-bold uppercase tracking-wide text-slate-900">
                  Start / Create Innings
                </h3>
                <form onSubmit={handleStartInnings} className="mt-4 space-y-3.5">
                  {inningsError && (
                    <p
                      role="alert"
                      className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
                    >
                      {inningsError}
                    </p>
                  )}
                  {inningsSuccess && (
                    <p
                      role="status"
                      className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3 text-xs font-medium text-[#005C3A]"
                    >
                      {inningsSuccess}
                    </p>
                  )}

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label
                        htmlFor="admin-batting-team"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Batting Team
                      </label>
                      <select
                        id="admin-batting-team"
                        value={battingTeam || activeMatch.team_a}
                        onChange={(e) => setBattingTeam(e.target.value)}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                      >
                        <option value={activeMatch.team_a}>
                          {activeMatch.team_a}
                        </option>
                        <option value={activeMatch.team_b}>
                          {activeMatch.team_b}
                        </option>
                      </select>
                    </div>
                    <div>
                      <label
                        htmlFor="admin-innings-number"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Innings Number
                      </label>
                      <input
                        id="admin-innings-number"
                        type="number"
                        min={1}
                        required
                        value={inningsNumber}
                        onChange={(e) => setInningsNumber(e.target.value)}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                      />
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={
                      creatingInnings || activeMatch.status === 'completed'
                    }
                    className="rounded-md border border-[#007A4D] bg-[#E6F4EE] px-4 py-2 text-sm font-semibold text-[#006B44] transition-colors hover:bg-[#007A4D] hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {creatingInnings ? 'Starting Innings...' : 'Start Innings'}
                  </button>
                </form>
              </section>

              <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div>
                    <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
                      Record Live Ball
                    </h3>
                    <p className="text-xs text-slate-500">
                      Bowl one delivery at a time to update scores, predictions, and WebSocket viewers in real time.
                    </p>
                  </div>
                </div>

                {!activeMatch.current_innings ? (
                  <p className="mt-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                    Start an innings first to record ball-by-ball deliveries.
                  </p>
                ) : activeMatch.status === 'completed' ? (
                  <p className="mt-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                    Match is completed; ball recording is closed.
                  </p>
                ) : (
                  <form onSubmit={handleRecordBall} className="mt-4 space-y-3.5">
                    {ballError && (
                      <p
                        role="alert"
                        className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
                      >
                        {ballError}
                      </p>
                    )}
                    {ballSuccess && (
                      <p
                        role="status"
                        className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3 text-xs font-medium text-[#005C3A]"
                      >
                        {ballSuccess}
                      </p>
                    )}

                    <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
                      {[
                        { id: 'dot', label: 'Dot (0)' },
                        { id: '1', label: '1 Run' },
                        { id: '2', label: '2 Runs' },
                        { id: '3', label: '3 Runs' },
                        { id: '4', label: 'Four (4)' },
                        { id: '6', label: 'Six (6)' },
                        { id: 'wide', label: 'Wide (+1)' },
                        { id: 'no_ball', label: 'No-ball (+1)' },
                        { id: 'wicket', label: 'Wicket' },
                      ].map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => setBallPreset(opt.id)}
                          className={`rounded border px-2.5 py-2 text-xs font-semibold transition-colors ${
                            ballPreset === opt.id
                              ? 'border-[#007A4D] bg-[#E6F4EE] text-[#006B44]'
                              : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>

                    <div className="grid gap-3 sm:grid-cols-3">
                      <div>
                        <label
                          htmlFor="admin-ball-batsman"
                          className="block text-xs font-semibold text-slate-700"
                        >
                          Batsman (optional)
                        </label>
                        <input
                          id="admin-ball-batsman"
                          type="text"
                          value={ballBatsman}
                          onChange={(e) => setBallBatsman(e.target.value)}
                          placeholder="e.g. Virat Kohli"
                          className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                        />
                      </div>
                      <div>
                        <label
                          htmlFor="admin-ball-bowler"
                          className="block text-xs font-semibold text-slate-700"
                        >
                          Bowler (optional)
                        </label>
                        <input
                          id="admin-ball-bowler"
                          type="text"
                          value={ballBowler}
                          onChange={(e) => setBallBowler(e.target.value)}
                          placeholder="e.g. Wanindu Hasaranga"
                          className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                        />
                      </div>
                      <div>
                        <label
                          htmlFor="admin-ball-commentary"
                          className="block text-xs font-semibold text-slate-700"
                        >
                          Commentary (blank = AI)
                        </label>
                        <input
                          id="admin-ball-commentary"
                          type="text"
                          value={ballCommentary}
                          onChange={(e) => setBallCommentary(e.target.value)}
                          placeholder="Auto Gemini if blank"
                          className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                        />
                      </div>
                    </div>

                    <button
                      type="submit"
                      disabled={recordingBall}
                      className="rounded-md bg-[#007A4D] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {recordingBall ? 'Recording Delivery...' : 'Bowl Live Ball'}
                    </button>
                  </form>
                )}
              </section>

              <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div>
                    <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
                      Match Simulation
                    </h3>
                    <p className="text-xs text-slate-500">
                      Runs ball-by-ball simulation across both innings via{' '}
                      <code className="rounded bg-slate-100 px-1 py-0.5 text-[11px] text-slate-800">
                        POST /api/matches/{activeMatch.id}/simulate/
                      </code>
                      .
                    </p>
                  </div>
                  <span
                    className={`rounded px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                      simulating
                        ? 'border border-red-200 bg-red-50 text-red-600'
                        : activeMatch.status === 'completed'
                          ? 'border border-slate-200 bg-slate-100 text-slate-700'
                          : 'border border-[#B7E1CD] bg-[#E6F4EE] text-[#006B44]'
                    }`}
                  >
                    {simulating
                      ? 'Simulating...'
                      : activeMatch.status === 'completed'
                        ? 'Completed'
                        : 'Ready'}
                  </span>
                </div>

                <form onSubmit={handleSimulate} className="mt-4 space-y-3.5">
                  {simError && (
                    <p
                      role="alert"
                      className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
                    >
                      {simError}
                    </p>
                  )}

                  {simResult && (
                    <div
                      role="status"
                      className="rounded-md border border-[#B7E1CD] bg-[#E6F4EE] p-3.5 text-xs text-[#005C3A]"
                    >
                      <p className="font-bold">
                        Simulation Completed: {simResult.result}
                      </p>
                      <p className="mt-1">
                        {simResult.deliveries_simulated} deliveries simulated (
                        {simResult.overs_per_innings} overs/innings).
                      </p>
                    </div>
                  )}

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label
                        htmlFor="admin-sim-overs"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Overs per Innings (1–20)
                      </label>
                      <input
                        id="admin-sim-overs"
                        type="number"
                        min={1}
                        max={20}
                        required
                        value={oversPerInnings}
                        onChange={(e) => setOversPerInnings(e.target.value)}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="admin-sim-seed"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Random Seed (optional)
                      </label>
                      <input
                        id="admin-sim-seed"
                        type="number"
                        value={simSeed}
                        onChange={(e) => setSimSeed(e.target.value)}
                        placeholder="e.g. 42"
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
                      />
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={
                      simulating || activeMatch.status === 'completed'
                    }
                    className="w-full rounded-md bg-[#007A4D] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {simulating
                      ? 'Simulating Match...'
                      : activeMatch.status === 'completed'
                        ? 'Match Already Completed'
                        : 'Run Match Simulation'}
                  </button>
                </form>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
