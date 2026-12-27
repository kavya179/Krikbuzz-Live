import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { clearTokens } from '../services/api';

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

function renderApp(initialEntries = ['/']) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <App />
    </MemoryRouter>
  );
}

describe('Phase 9.1: Live Match Centre Integration', () => {
  beforeEach(() => {
    clearTokens();
    window.sessionStorage.clear();
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('fetches and displays real matches on HomePage, supports filters, empty, and error retry', async () => {
    const user = userEvent.setup();
    let failMatchesOnce = true;

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/health/')) {
        return Promise.resolve(jsonResponse({ status: 'ok' }));
      }
      if (target.endsWith('/matches/')) {
        if (failMatchesOnce) {
          failMatchesOnce = false;
          return Promise.resolve(jsonResponse({ detail: 'Server error' }, 500));
        }
        return Promise.resolve(
          jsonResponse([
            {
              id: 7,
              team_a: 'India',
              team_b: 'Australia',
              status: 'live',
              venue: 'MCG',
              start_time: '2026-12-25T14:00:00Z',
              current_innings: {
                id: 1,
                match: 7,
                innings_number: 1,
                batting_team: 'India',
                bowling_team: 'Australia',
                total_runs: 42,
                wickets: 1,
                legal_balls: 24,
                overs: '4.0',
                run_rate: 10.5,
              },
            },
          ])
        );
      }
      if (target.includes('/matches/?status=completed')) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/']);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Server error');
    });

    await user.click(screen.getByRole('button', { name: /retry/i }));

    await waitFor(() => {
      expect(screen.getByText('India')).toBeInTheDocument();
    });
    expect(screen.getByText('42/1 (4.0 ov)')).toBeInTheDocument();
    const matchLink = screen.getByRole('link', { name: /india/i });
    expect(matchLink).toHaveAttribute('href', '/matches/7');

    await user.click(screen.getByRole('button', { name: /^completed$/i }));
    await waitFor(() => {
      expect(screen.getByText(/no completed matches found/i)).toBeInTheDocument();
    });

    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes('/matches/?status=completed'))
    ).toBe(true);
  });

  it('loads MatchDetailsPage, updates live scoreboard via WebSocket without duplicates, reconnects with since, and refreshes AI commentary', async () => {
    const user = userEvent.setup();
    let ballFetchCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/matches/12/')) {
        return Promise.resolve(
          jsonResponse({
            id: 12,
            team_a: 'England',
            team_b: 'Pakistan',
            status: 'live',
            venue: "Lord's",
            start_time: '2026-12-25T14:00:00Z',
            current_innings: {
              id: 3,
              match: 12,
              innings_number: 1,
              batting_team: 'England',
              bowling_team: 'Pakistan',
              total_runs: 10,
              wickets: 0,
              legal_balls: 1,
              overs: '0.1',
              run_rate: 60.0,
            },
            innings: [
              {
                id: 3,
                match: 12,
                innings_number: 1,
                batting_team: 'England',
                bowling_team: 'Pakistan',
                total_runs: 10,
                wickets: 0,
                legal_balls: 1,
                overs: '0.1',
                run_rate: 60.0,
              },
            ],
          })
        );
      }
      if (target.includes('/matches/12/balls/')) {
        ballFetchCount += 1;
        if (ballFetchCount === 1) {
          return Promise.resolve(
            jsonResponse([
              {
                id: 101,
                innings: 3,
                innings_number: 1,
                sequence_number: 1,
                over_number: 0,
                ball_number: 1,
                runs: 4,
                extras: 0,
                extra_type: 'none',
                is_legal_delivery: true,
                is_wicket: false,
                wicket_details: null,
                commentary: 'Crisp boundary on ball one.',
                timestamp: '2026-12-25T14:01:00Z',
              },
            ])
          );
        }
        return Promise.resolve(
          jsonResponse([
            {
              id: 101,
              innings: 3,
              innings_number: 1,
              sequence_number: 1,
              over_number: 0,
              ball_number: 1,
              runs: 4,
              extras: 0,
              extra_type: 'none',
              is_legal_delivery: true,
              is_wicket: false,
              wicket_details: null,
              commentary: 'Crisp boundary on ball one.',
              timestamp: '2026-12-25T14:01:00Z',
            },
            {
              id: 102,
              innings: 3,
              innings_number: 1,
              sequence_number: 2,
              over_number: 0,
              ball_number: 2,
              runs: 6,
              extras: 0,
              extra_type: 'none',
              is_legal_delivery: true,
              is_wicket: false,
              wicket_details: null,
              commentary: 'AI commentary: Six runs over long-on!',
              timestamp: '2026-12-25T14:02:00Z',
            },
          ])
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/matches/12']);

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'England vs Pakistan' })
      ).toBeInTheDocument();
    });

    expect(screen.getByText('10/0')).toBeInTheDocument();
    expect(screen.getByText('Crisp boundary on ball one.')).toBeInTheDocument();
    await waitFor(() => {
      expect(MockWebSocket.instances).toHaveLength(1);
    });
    expect(MockWebSocket.instances[0].url).toContain('matchId=12&since=1');

    act(() => {
      MockWebSocket.instances[0].open();
    });
    expect(screen.getByText('Live Connected')).toBeInTheDocument();

    // Emit live ball event (seq=2) initially with blank commentary
    const ball2Event = {
      type: 'ball',
      seq: 2,
      delivery: {
        id: 102,
        innings: 3,
        innings_number: 1,
        sequence_number: 2,
        over_number: 0,
        ball_number: 2,
        runs: 6,
        extras: 0,
        extra_type: 'none',
        is_legal_delivery: true,
        is_wicket: false,
        wicket_details: null,
        commentary: '',
        timestamp: '2026-12-25T14:02:00Z',
      },
      scoreboard: {
        match_id: 12,
        status: 'live',
        current_innings_id: 3,
        innings_id: 3,
        innings_number: 1,
        batting_team: 'England',
        bowling_team: 'Pakistan',
        total_runs: 16,
        wickets: 0,
        legal_balls: 2,
        overs: '0.2',
        run_rate: 48.0,
      },
    };

    act(() => {
      MockWebSocket.instances[0].emitMessage(ball2Event);
      // Duplicate emission of same delivery id should not duplicate row
      MockWebSocket.instances[0].emitMessage(ball2Event);
    });

    expect(screen.getByText('16/0')).toBeInTheDocument();
    expect(screen.getByText('0.2 ov • RR 48.00')).toBeInTheDocument();
    expect(screen.getByText('2 deliveries recorded')).toBeInTheDocument();

    // Async AI commentary refresh populates ball 102 without duplicating it
    await waitFor(
      () => {
        expect(
          screen.getByText('AI commentary: Six runs over long-on!')
        ).toBeInTheDocument();
      },
      { timeout: 3500 }
    );
    expect(screen.getByText('2 deliveries recorded')).toBeInTheDocument();

    // Simulate WebSocket disconnect and manual reconnect using updated since=2
    act(() => {
      MockWebSocket.instances[0].close();
    });
    expect(screen.getByText('Disconnected')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /reconnect/i }));
    expect(MockWebSocket.instances).toHaveLength(2);
    expect(MockWebSocket.instances[1].url).toContain('matchId=12&since=2');

    act(() => {
      MockWebSocket.instances[1].open();
    });
    expect(screen.getByText('Live Connected')).toBeInTheDocument();
  });

  it('displays not-found error state when match does not exist', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      Promise.resolve(jsonResponse({ detail: 'Not found.' }, 404))
    );

    renderApp(['/matches/9999']);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Match not found.');
    });
  });

  it('displays both final scores on completed-match cards without breaking live cards', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/health/')) {
        return Promise.resolve(jsonResponse({ status: 'ok' }));
      }
      if (target.endsWith('/matches/')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 20,
              team_a: 'India',
              team_b: 'England',
              status: 'live',
              venue: 'Eden Gardens',
              start_time: '2026-12-27T14:00:00Z',
              current_innings: {
                id: 201,
                match: 20,
                innings_number: 1,
                batting_team: 'India',
                bowling_team: 'England',
                total_runs: 55,
                wickets: 2,
                legal_balls: 36,
                overs: '6.0',
                run_rate: 9.17,
              },
              innings: [
                {
                  id: 201,
                  match: 20,
                  innings_number: 1,
                  batting_team: 'India',
                  bowling_team: 'England',
                  total_runs: 55,
                  wickets: 2,
                  legal_balls: 36,
                  overs: '6.0',
                  run_rate: 9.17,
                },
              ],
            },
            {
              id: 21,
              team_a: 'Australia',
              team_b: 'New Zealand',
              status: 'completed',
              venue: 'SCG',
              start_time: '2026-12-26T10:00:00Z',
              current_innings: {
                id: 203,
                match: 21,
                innings_number: 2,
                batting_team: 'New Zealand',
                bowling_team: 'Australia',
                total_runs: 112,
                wickets: 4,
                legal_balls: 60,
                overs: '10.0',
                run_rate: 11.2,
              },
              innings: [
                {
                  id: 202,
                  match: 21,
                  innings_number: 1,
                  batting_team: 'Australia',
                  bowling_team: 'New Zealand',
                  total_runs: 118,
                  wickets: 5,
                  legal_balls: 60,
                  overs: '10.0',
                  run_rate: 11.8,
                },
                {
                  id: 203,
                  match: 21,
                  innings_number: 2,
                  batting_team: 'New Zealand',
                  bowling_team: 'Australia',
                  total_runs: 112,
                  wickets: 4,
                  legal_balls: 60,
                  overs: '10.0',
                  run_rate: 11.2,
                },
              ],
            },
          ])
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/']);

    expect(await screen.findByText('55/2 (6.0 ov)')).toBeInTheDocument();
    expect(screen.getByText('Bowling')).toBeInTheDocument();
    expect(screen.getByText('118/5 (10.0 ov)')).toBeInTheDocument();
    expect(screen.getByText('112/4 (10.0 ov)')).toBeInTheDocument();
  });
});
