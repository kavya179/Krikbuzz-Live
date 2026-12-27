import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { clearTokens, setTokens } from '../services/api';

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

class MockWebSocket {
  static instances = [];

  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.onopen = null;
    this.onmessage = null;
    this.onerror = null;
    this.onclose = null;
    MockWebSocket.instances.push(this);
  }

  open() {
    this.readyState = 1;
    if (this.onopen) this.onopen();
  }

  emitMessage(payload) {
    if (this.onmessage) {
      this.onmessage({ data: JSON.stringify(payload) });
    }
  }

  close() {
    this.readyState = 3;
    if (this.onclose) this.onclose();
  }
}

function renderApp(initialPath = '/') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>
  );
}

describe('Fan Experience: Next-Ball Predictions, AI Match Summary & Leaderboard', () => {
  beforeEach(() => {
    clearTokens();
    window.sessionStorage.clear();
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('plays Next Delivery Prediction game, updates commentary pending->ready/failed via WS, and renders AI Match Summary', async () => {
    const user = userEvent.setup();
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'fan-refresh');
    setTokens({ access: 'fan-access', refresh: 'fan-refresh' });

    let nextBallFetchCount = 0;
    let summaryGetCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation((url, init = {}) => {
      const target = String(url);
      if (target.endsWith('/auth/me/')) {
        return Promise.resolve(
          jsonResponse({ id: 5, name: 'Sachin Fan', email: 'sachin@example.com', role: 'fan' })
        );
      }
      if (target.endsWith('/matches/22/')) {
        return Promise.resolve(
          jsonResponse({
            id: 22,
            team_a: 'India',
            team_b: 'Australia',
            status: 'live',
            venue: 'MCG',
            start_time: '2026-12-27T14:00:00Z',
            current_innings: {
              id: 8,
              match: 22,
              innings_number: 1,
              batting_team: 'India',
              bowling_team: 'Australia',
              total_runs: 10,
              wickets: 0,
              legal_balls: 2,
              overs: '0.2',
              run_rate: 30.0,
            },
            innings: [
              {
                id: 8,
                match: 22,
                innings_number: 1,
                batting_team: 'India',
                bowling_team: 'Australia',
                total_runs: 10,
                wickets: 0,
                legal_balls: 2,
                overs: '0.2',
                run_rate: 30.0,
              },
            ],
          })
        );
      }
      if (target.includes('/matches/22/balls/')) {
        return Promise.resolve(jsonResponse([]));
      }
      if (target.endsWith('/matches/22/predictions/')) {
        return Promise.resolve(jsonResponse([]));
      }
      if (target.endsWith('/matches/22/leaderboard/')) {
        return Promise.resolve(jsonResponse({ match_id: 22, leaderboard: [] }));
      }
      if (target.endsWith('/matches/22/summary/') && (init.method || 'GET') === 'GET') {
        summaryGetCalls += 1;
        return Promise.resolve(
          jsonResponse({
            match_id: 22,
            available: true,
            cached: false,
            latest_seq: 3,
            summary: {
              innings_overview: 'India are 14/0 after 0.3 overs at MCG.',
              batting_performance: '14 runs scored with 1 four and zero extras.',
              bowling_performance: 'Australia yet to take a wicket.',
              important_wickets: 'No wickets have fallen yet.',
              match_situation: 'India off to a rapid start in the 1st innings.',
              highlights: [
                'Four struck on delivery #3.',
                'Run rate climbs to 28.00.',
                'Australia still searching for a breakthrough.',
              ],
            },
          })
        );
      }
      if (target.endsWith('/matches/22/summary/') && init.method === 'POST') {
        return Promise.resolve(
          jsonResponse({
            match_id: 22,
            available: true,
            cached: true,
            latest_seq: 3,
            summary: {
              innings_overview: 'India are 14/0 after 0.3 overs at MCG.',
              batting_performance: '14 runs scored with 1 four and zero extras.',
              bowling_performance: 'Australia yet to take a wicket.',
              important_wickets: 'No wickets have fallen yet.',
              match_situation: 'India off to a rapid start in the 1st innings.',
              highlights: [
                'Four struck on delivery #3.',
                'Run rate climbs to 28.00.',
                'Australia still searching for a breakthrough.',
              ],
            },
          })
        );
      }
      if (
        target.endsWith('/matches/22/next-ball-predictions/') &&
        (init.method || 'GET') === 'GET'
      ) {
        nextBallFetchCount += 1;
        if (nextBallFetchCount === 1) {
          return Promise.resolve(
            jsonResponse({
              match_id: 22,
              available: true,
              unavailable_reason: '',
              innings_id: 8,
              innings_number: 1,
              next_sequence_number: 3,
              summary: {
                total_points: 0,
                scored_predictions: 0,
                correct_predictions: 0,
                accuracy: 0.0,
              },
              match_summary: {
                total_points: 0,
                scored_predictions: 0,
                correct_predictions: 0,
                accuracy: 0.0,
              },
              predictions: [],
            })
          );
        }
        return Promise.resolve(
          jsonResponse({
            match_id: 22,
            available: true,
            unavailable_reason: '',
            innings_id: 8,
            innings_number: 1,
            next_sequence_number: 4,
            summary: {
              total_points: 10,
              scored_predictions: 1,
              correct_predictions: 1,
              accuracy: 100.0,
            },
            match_summary: {
              total_points: 10,
              scored_predictions: 1,
              correct_predictions: 1,
              accuracy: 100.0,
            },
            predictions: [
              {
                id: 91,
                match: 22,
                innings: 8,
                innings_number: 1,
                target_sequence_number: 3,
                predicted_outcome: '4',
                predicted_label: 'Four',
                is_locked: true,
                is_scored: true,
                actual_outcome: '4',
                actual_label: 'Four',
                is_correct: true,
                points_awarded: 10,
              },
            ],
          })
        );
      }
      if (
        target.endsWith('/matches/22/next-ball-predictions/') &&
        init.method === 'POST'
      ) {
        return Promise.resolve(
          jsonResponse(
            {
              id: 91,
              match: 22,
              innings: 8,
              innings_number: 1,
              target_sequence_number: 3,
              predicted_outcome: '4',
              predicted_label: 'Four',
              is_locked: false,
              is_scored: false,
              actual_outcome: null,
              actual_label: null,
              is_correct: null,
              points_awarded: 0,
            },
            201
          )
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp('/matches/22');

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'India vs Australia' })).toBeInTheDocument();
    });
    // Summary should NOT be called on initial Commentary tab render
    expect(summaryGetCalls).toBe(0);

    // Predict the Next Delivery is immediately visible on MatchDetailsPage alongside Commentary
    expect(
      screen.getByRole('region', { name: /predict the next delivery/i })
    ).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /^wide\b/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^no-ball\b/i })).toBeInTheDocument();
    expect(screen.getByText(/Inn 1 • Delivery #3/i)).toBeInTheDocument();

    // Next-ball prediction flow
    await user.click(screen.getByRole('button', { name: /four/i }));
    await user.click(screen.getByRole('button', { name: /predict next ball/i }));
    expect(await screen.findByText(/Locked in "Four" for Ball #3/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Prediction Locked/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Waiting for actual delivery\.\.\./i)).toBeInTheDocument();

    // Emit ball #3 with batsman/bowler & pending commentary -> then commentary WS update
    const matchWs = MockWebSocket.instances.find((ws) => ws.url.includes('matchId=22'));
    expect(matchWs).toBeTruthy();

    act(() => {
      matchWs.open();
      matchWs.emitMessage({
        type: 'ball',
        seq: 3,
        delivery: {
          id: 303,
          innings: 8,
          innings_number: 1,
          sequence_number: 3,
          match_sequence: 3,
          over_number: 0,
          ball_number: 3,
          batsman: 'Virat Kohli',
          bowler: 'Mitchell Starc',
          runs: 4,
          extras: 0,
          extra_type: 'none',
          is_legal_delivery: true,
          is_wicket: false,
          wicket_details: null,
          commentary: '',
          commentary_status: 'pending',
          timestamp: '2026-12-27T14:05:00Z',
        },
        scoreboard: {
          match_id: 22,
          status: 'live',
          current_innings_id: 8,
          innings_id: 8,
          innings_number: 1,
          batting_team: 'India',
          bowling_team: 'Australia',
          total_runs: 14,
          wickets: 0,
          legal_balls: 3,
          overs: '0.3',
          run_rate: 28.0,
        },
      });
    });

    expect(screen.getByText('Mitchell Starc to Virat Kohli')).toBeInTheDocument();
    expect(screen.getByText(/Generating AI commentary\.\.\./i)).toBeInTheDocument();
    expect(await screen.findByText('10 pts')).toBeInTheDocument();
    expect(screen.getByText('100%')).toBeInTheDocument();
    expect(screen.getAllByText(/Correct \(\+10 pts\)/i).length).toBeGreaterThanOrEqual(1);

    // WebSocket commentary update arrives asynchronously
    act(() => {
      matchWs.emitMessage({
        type: 'commentary',
        delivery_id: 303,
        match_sequence: 3,
        commentary: 'Crisp cover drive for four!',
        commentary_status: 'ready',
      });
    });

    expect(screen.getByText('Crisp cover drive for four!')).toBeInTheDocument();
    expect(screen.queryByText(/Generating AI commentary\.\.\./i)).not.toBeInTheDocument();

    // Open AI Match Summary tab -> loads structured summary & highlights
    await user.click(screen.getByRole('tab', { name: /ai match summary/i }));
    expect(await screen.findByText('India are 14/0 after 0.3 overs at MCG.')).toBeInTheDocument();
    expect(screen.getByText('Four struck on delivery #3.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /refresh summary/i }));
    expect(await screen.findByText(/Cached • Seq #3/i)).toBeInTheDocument();
  });

  it('displays logged-in Play & Predict hub on HomePage and global LeaderboardPage', async () => {
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'fan-refresh');
    setTokens({ access: 'fan-access', refresh: 'fan-refresh' });

    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/auth/me/')) {
        return Promise.resolve(
          jsonResponse({ id: 5, name: 'Virat Fan', email: 'v@example.com', role: 'fan' })
        );
      }
      if (target.endsWith('/health/')) {
        return Promise.resolve(jsonResponse({ status: 'ok' }));
      }
      if (target.endsWith('/predictions/me/')) {
        return Promise.resolve(
          jsonResponse({
            summary: {
              total_points: 40,
              scored_predictions: 5,
              correct_predictions: 4,
              accuracy: 80.0,
            },
          })
        );
      }
      if (target.endsWith('/predictions/leaderboard/')) {
        return Promise.resolve(
          jsonResponse({
            leaderboard: [
              {
                rank: 1,
                user_id: 5,
                name: 'Virat Fan',
                total_points: 40,
                scored_predictions: 5,
                exact_hits: 4,
                accuracy: 80.0,
              },
            ],
          })
        );
      }
      if (target.endsWith('/matches/')) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const { unmount } = renderApp('/');
    expect(await screen.findByText(/Play & Predict — Virat Fan/i)).toBeInTheDocument();
    expect(await screen.findByText('40 pts')).toBeInTheDocument();
    expect(screen.getByText('80%')).toBeInTheDocument();
    unmount();

    renderApp('/leaderboard');
    expect(await screen.findByRole('heading', { name: /Fan Prediction Leaderboard/i })).toBeInTheDocument();
    expect(await screen.findByText('#1')).toBeInTheDocument();
    expect(screen.getByText('80.0%')).toBeInTheDocument();
    expect(screen.getByText('40')).toBeInTheDocument();
  });

  it('shows visitor preview and login CTA for Predict the Next Delivery when logged out', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/matches/22/')) {
        return Promise.resolve(
          jsonResponse({
            id: 22,
            team_a: 'India',
            team_b: 'Australia',
            status: 'live',
            venue: 'MCG',
            start_time: '2026-12-27T14:00:00Z',
            current_innings: {
              id: 8,
              match: 22,
              innings_number: 1,
              batting_team: 'India',
              bowling_team: 'Australia',
              total_runs: 10,
              wickets: 0,
              legal_balls: 2,
              overs: '0.2',
              run_rate: 30.0,
            },
            innings: [],
          })
        );
      }
      if (target.includes('/matches/22/balls/')) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp('/matches/22');

    expect(await screen.findByRole('heading', { name: 'India vs Australia' })).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: /predict the next delivery/i })
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /login to predict/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/prediction choices preview/i)).toBeInTheDocument();
    expect(screen.getByText('No-ball')).toBeInTheDocument();
  });

  it('renders empty and retry error states on LeaderboardPage cleanly', async () => {
    const user = userEvent.setup();
    let failFirst = true;

    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/predictions/leaderboard/')) {
        if (failFirst) {
          failFirst = false;
          return Promise.resolve(jsonResponse({ detail: 'Temporary error' }, 500));
        }
        return Promise.resolve(jsonResponse({ leaderboard: [] }, 200));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp('/leaderboard');

    expect(await screen.findByText(/Temporary error/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /retry/i }));
    expect(
      await screen.findByText(/No scored predictions yet\. Open a live match/i)
    ).toBeInTheDocument();
  });

  it('renders full completed match experience with scoreboard, innings, scorecard, commentary, AI summary, Ask Match, and preserved prediction history', async () => {
    const user = userEvent.setup();
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'fan-refresh');
    setTokens({ access: 'fan-access', refresh: 'fan-refresh' });

    vi.spyOn(globalThis, 'fetch').mockImplementation((url, init = {}) => {
      const target = String(url);
      if (target.endsWith('/auth/me/')) {
        return Promise.resolve(
          jsonResponse({ id: 5, name: 'Dhoni Fan', email: 'msd@example.com', role: 'fan' })
        );
      }
      if (target.endsWith('/matches/44/')) {
        return Promise.resolve(
          jsonResponse({
            id: 44,
            team_a: 'India',
            team_b: 'Australia',
            status: 'completed',
            result: 'India won by 10 run(s)',
            venue: 'Wankhede Stadium',
            start_time: '2026-12-27T12:00:00Z',
            current_innings: {
              id: 42,
              match: 44,
              innings_number: 2,
              batting_team: 'Australia',
              bowling_team: 'India',
              total_runs: 4,
              wickets: 1,
              legal_balls: 2,
              overs: '0.2',
              run_rate: 12.0,
            },
            innings: [
              {
                id: 41,
                match: 44,
                innings_number: 1,
                batting_team: 'India',
                bowling_team: 'Australia',
                total_runs: 14,
                wickets: 0,
                legal_balls: 2,
                overs: '0.2',
                run_rate: 42.0,
              },
              {
                id: 42,
                match: 44,
                innings_number: 2,
                batting_team: 'Australia',
                bowling_team: 'India',
                total_runs: 4,
                wickets: 1,
                legal_balls: 2,
                overs: '0.2',
                run_rate: 12.0,
              },
            ],
          })
        );
      }
      if (target.includes('/matches/44/balls/')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 701,
              innings: 41,
              innings_number: 1,
              sequence_number: 1,
              match_sequence: 1,
              over_number: 0,
              ball_number: 1,
              batsman: 'Virat Kohli',
              bowler: 'Mitchell Starc',
              runs: 4,
              extras: 0,
              extra_type: 'none',
              is_legal_delivery: true,
              is_wicket: false,
              wicket_details: null,
              commentary: 'Kohli drives smoothly through extra cover for four.',
              commentary_status: 'ready',
              timestamp: '2026-12-27T12:05:00Z',
            },
          ])
        );
      }
      if (target.endsWith('/matches/44/next-ball-predictions/')) {
        return Promise.resolve(
          jsonResponse({
            match_id: 44,
            available: false,
            unavailable_reason: 'This match has ended. New predictions are closed.',
            innings_id: 42,
            innings_number: 2,
            next_sequence_number: null,
            summary: { total_points: 10, scored_predictions: 1, correct_predictions: 1, accuracy: 100.0 },
            match_summary: { total_points: 10, scored_predictions: 1, correct_predictions: 1, accuracy: 100.0 },
            predictions: [
              {
                id: 801,
                match: 44,
                innings: 41,
                innings_number: 1,
                target_sequence_number: 1,
                predicted_outcome: '4',
                predicted_label: 'Four',
                is_locked: true,
                is_scored: true,
                actual_outcome: '4',
                actual_label: 'Four',
                is_correct: true,
                points_awarded: 10,
              },
            ],
          })
        );
      }
      if (target.endsWith('/matches/44/predictions/')) {
        return Promise.resolve(jsonResponse([]));
      }
      if (target.endsWith('/matches/44/leaderboard/')) {
        return Promise.resolve(
          jsonResponse({
            match_id: 44,
            leaderboard: [
              { rank: 1, user_id: 5, name: 'Dhoni Fan', exact_hits: 1, scored_predictions: 1, total_points: 10 },
            ],
          })
        );
      }
      if (target.endsWith('/matches/44/summary/')) {
        return Promise.resolve(
          jsonResponse({
            match_id: 44,
            available: true,
            cached: true,
            latest_seq: 1,
            summary: {
              innings_overview: 'India scored 14/0; Australia made 4/1.',
              batting_performance: 'Kohli hit a four.',
              bowling_performance: 'India took 1 wicket.',
              important_wickets: 'Australia lost 1 wicket.',
              match_situation: 'India won by 10 run(s).',
              highlights: ['Kohli hit 4.', 'India won by 10 runs.', 'Completed cleanly.'],
            },
          })
        );
      }
      if (target.endsWith('/matches/44/ask/') && init.method === 'POST') {
        return Promise.resolve(
          jsonResponse({ answer: 'India won the completed match by 10 runs.' })
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp('/matches/44');

    // Final scoreboard, result, all innings, and commentary preserved; no WS Reconnect needed
    expect(await screen.findByText('India won by 10 run(s)')).toBeInTheDocument();
    expect(screen.getByText('Final Scoreboard')).toBeInTheDocument();
    expect(screen.getByText('14/0')).toBeInTheDocument();
    expect(screen.getByText('4/1')).toBeInTheDocument();
    expect(screen.getByText('Kohli drives smoothly through extra cover for four.')).toBeInTheDocument();

    // Predictions closed message + preserved prediction performance & history
    expect(screen.getByText('This match has ended. New predictions are closed.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /predict next ball/i })).not.toBeInTheDocument();
    expect(await screen.findByText(/Your Match Performance/i)).toBeInTheDocument();
    expect(screen.getByText('10 pts')).toBeInTheDocument();
    expect(screen.getByText(/Correct \(\+10 pts\)/i)).toBeInTheDocument();

    // Scorecard tab displays batting/bowling tables from recorded deliveries
    await user.click(screen.getByRole('tab', { name: /scorecard/i }));
    expect(screen.getByRole('cell', { name: 'Virat Kohli' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Mitchell Starc' })).toBeInTheDocument();

    // AI Match Summary tab works for completed match
    await user.click(screen.getByRole('tab', { name: /ai match summary/i }));
    expect(await screen.findByText('India scored 14/0; Australia made 4/1.')).toBeInTheDocument();

    // Ask the Match works for completed match
    await user.click(screen.getByRole('tab', { name: /ask the match/i }));
    await user.type(screen.getByLabelText(/ask a question about the match/i), 'Who won?');
    await user.click(screen.getByRole('button', { name: /ask match/i }));
    expect(await screen.findByText('India won the completed match by 10 runs.')).toBeInTheDocument();

    // Predictions & Leaderboard tab still works with closed message & leaderboard rankings
    await user.click(screen.getByRole('tab', { name: /predictions & leaderboard/i }));
    expect(await screen.findByRole('cell', { name: /Dhoni Fan/i })).toBeInTheDocument();
    expect(screen.getAllByText('This match has ended. New predictions are closed.').length).toBeGreaterThanOrEqual(2);
  });
});
