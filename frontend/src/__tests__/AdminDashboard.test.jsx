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

function renderAt(initialPath = '/admin') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>
  );
}

const ADMIN_USER = {
  id: 1,
  name: 'Admin User',
  email: 'admin@example.com',
  role: 'admin',
};

const FAN_USER = {
  id: 2,
  name: 'Fan User',
  email: 'fan@example.com',
  role: 'fan',
};

describe('Phase 9.3: Admin Dashboard Integration', () => {
  beforeEach(() => {
    clearTokens();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    clearTokens();
    window.sessionStorage.clear();
  });

  it('redirects unauthenticated users from /admin to /login', async () => {
    vi.stubGlobal('fetch', vi.fn());
    renderAt('/admin');

    expect(
      await screen.findByRole('heading', { name: /Welcome back/i })
    ).toBeInTheDocument();
  });

  it('hides admin navigation from fan users and denies direct /admin access', async () => {
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'fan-refresh');
    setTokens({ access: 'fan-access', refresh: 'fan-refresh' });

    vi.stubGlobal(
      'fetch',
      vi.fn(async (url) => {
        const urlStr = String(url);
        if (urlStr.endsWith('/auth/me/')) {
          return jsonResponse(FAN_USER);
        }
        return jsonResponse({ detail: 'Not found' }, 404);
      })
    );

    renderAt('/admin');

    expect(
      await screen.findByText(/Admin Access Required/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/403 • Access Denied/i)).toBeInTheDocument();
    expect(
      screen.queryByRole('link', { name: /^Admin$/i })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('link', { name: /Admin Dashboard/i })
    ).not.toBeInTheDocument();
  });

  it('allows admin to view navbar link, create a match, and start an innings', async () => {
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'admin-refresh');
    setTokens({ access: 'admin-access', refresh: 'admin-refresh' });

    const matches = [];
    const matchDetailsById = {};

    const fetchMock = vi.fn(async (url, init = {}) => {
      const urlStr = String(url);
      const method = (init.method || 'GET').toUpperCase();

      if (urlStr.endsWith('/auth/me/')) {
        return jsonResponse(ADMIN_USER);
      }
      if (urlStr.endsWith('/matches/') && method === 'GET') {
        return jsonResponse(matches);
      }
      if (urlStr.endsWith('/matches/') && method === 'POST') {
        const body = JSON.parse(init.body);
        const created = {
          id: 21,
          team_a: body.team_a,
          team_b: body.team_b,
          venue: body.venue,
          status: body.status,
          start_time: body.start_time,
          current_innings: null,
          innings: [],
        };
        matches.splice(0, matches.length, created);
        matchDetailsById[21] = { ...created };
        return jsonResponse(created, 201);
      }
      if (urlStr.endsWith('/matches/21/') && method === 'GET') {
        return jsonResponse(matchDetailsById[21]);
      }
      if (urlStr.endsWith('/matches/21/innings/') && method === 'POST') {
        const body = JSON.parse(init.body);
        const innings = {
          id: 501,
          match: 21,
          innings_number: Number(body.innings_number || 1),
          batting_team: body.batting_team,
          bowling_team: body.bowling_team,
          total_runs: 0,
          wickets: 0,
          legal_balls: 0,
          overs: '0.0',
          run_rate: 0.0,
        };
        matchDetailsById[21] = {
          ...matchDetailsById[21],
          status: 'live',
          current_innings: innings,
          innings: [innings],
        };
        matches[0] = { ...matchDetailsById[21] };
        return jsonResponse(innings, 201);
      }
      return jsonResponse({ detail: 'Not found' }, 404);
    });
    vi.stubGlobal('fetch', fetchMock);

    const user = userEvent.setup();
    renderAt('/admin');

    expect(
      await screen.findByRole('heading', { name: /Admin Match Dashboard/i })
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /^Admin$/i })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Team A/i), 'India');
    await user.type(screen.getByLabelText(/Team B/i), 'England');
    await user.type(screen.getByLabelText(/Venue/i), 'Lord’s');
    await user.click(screen.getByRole('button', { name: /Create Match/i }));

    expect(
      await screen.findByText(/Created Match #21: India vs England\./i)
    ).toBeInTheDocument();
    expect(screen.getByText(/No innings started yet\./i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Start Innings/i }));

    expect(
      await screen.findByText(/Started Innings 1: India batting\./i)
    ).toBeInTheDocument();
    expect(await screen.findByText(/Inn 1 • India/i)).toBeInTheDocument();
  });

  it('runs match simulation, prevents duplicate requests while in-flight, and refreshes scoreboard', async () => {
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'admin-refresh');
    setTokens({ access: 'admin-access', refresh: 'admin-refresh' });

    let currentMatch = {
      id: 30,
      team_a: 'Australia',
      team_b: 'New Zealand',
      venue: 'SCG',
      status: 'upcoming',
      start_time: '2026-12-26T10:00:00Z',
      current_innings: null,
      innings: [],
    };

    let resolveSimulation;
    let simulateCalls = 0;

    vi.stubGlobal(
      'fetch',
      vi.fn((url, init = {}) => {
        const urlStr = String(url);
        const method = (init.method || 'GET').toUpperCase();

        if (urlStr.endsWith('/auth/me/')) {
          return Promise.resolve(jsonResponse(ADMIN_USER));
        }
        if (urlStr.endsWith('/matches/') && method === 'GET') {
          return Promise.resolve(jsonResponse([currentMatch]));
        }
        if (urlStr.endsWith('/matches/30/') && method === 'GET') {
          return Promise.resolve(jsonResponse(currentMatch));
        }
        if (urlStr.endsWith('/matches/30/simulate/') && method === 'POST') {
          simulateCalls += 1;
          return new Promise((resolve) => {
            resolveSimulation = resolve;
          });
        }
        return Promise.resolve(jsonResponse({ detail: 'Not found' }, 404));
      })
    );

    const user = userEvent.setup();
    renderAt('/admin');

    const simButton = await screen.findByRole('button', {
      name: /Run Match Simulation/i,
    });
    await user.click(simButton);

    await waitFor(() => {
      expect(simulateCalls).toBe(1);
    });
    const busyButton = screen.getByRole('button', {
      name: /Simulating Match\.\.\./i,
    });
    expect(busyButton).toBeDisabled();

    // Clicking again while simulation is in-flight must not trigger a second POST
    await user.click(busyButton);
    expect(simulateCalls).toBe(1);

    const completedInnings = [
      {
        id: 701,
        match: 30,
        innings_number: 1,
        batting_team: 'Australia',
        bowling_team: 'New Zealand',
        total_runs: 18,
        wickets: 1,
        legal_balls: 12,
        overs: '2.0',
        run_rate: 9.0,
      },
      {
        id: 702,
        match: 30,
        innings_number: 2,
        batting_team: 'New Zealand',
        bowling_team: 'Australia',
        total_runs: 15,
        wickets: 2,
        legal_balls: 12,
        overs: '2.0',
        run_rate: 7.5,
      },
    ];

    currentMatch = {
      ...currentMatch,
      status: 'completed',
      current_innings: completedInnings[1],
      innings: completedInnings,
    };

    await act(async () => {
      resolveSimulation(
        jsonResponse({
          match_id: 30,
          status: 'completed',
          overs_per_innings: 2,
          deliveries_simulated: 24,
          result: 'Australia won by 3 runs',
          innings: completedInnings,
        })
      );
    });

    expect(
      await screen.findByText(/Simulation Completed: Australia won by 3 runs/i)
    ).toBeInTheDocument();
    expect(await screen.findByText('18/1')).toBeInTheDocument();
    expect(await screen.findByText('15/2')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Match Already Completed/i })
    ).toBeDisabled();
  });

  it('displays clear messages for 401, 403, 404, and 409 API errors', async () => {
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'admin-refresh');
    setTokens({ access: 'admin-access', refresh: 'admin-refresh' });

    const matchFixture = {
      id: 40,
      team_a: 'South Africa',
      team_b: 'Pakistan',
      venue: 'Cape Town',
      status: 'upcoming',
      start_time: '2026-12-27T10:00:00Z',
      current_innings: null,
      innings: [],
    };

    let simErrorStatus = 409;

    vi.stubGlobal(
      'fetch',
      vi.fn(async (url, init = {}) => {
        const urlStr = String(url);
        const method = (init.method || 'GET').toUpperCase();

        if (urlStr.endsWith('/auth/me/')) {
          return jsonResponse(ADMIN_USER);
        }
        if (urlStr.endsWith('/auth/token/refresh/')) {
          return jsonResponse({ detail: 'Token is invalid or expired' }, 401);
        }
        if (urlStr.endsWith('/matches/') && method === 'GET') {
          return jsonResponse([matchFixture]);
        }
        if (urlStr.endsWith('/matches/40/') && method === 'GET') {
          return jsonResponse(matchFixture);
        }
        if (urlStr.endsWith('/matches/') && method === 'POST') {
          return jsonResponse({ detail: 'Authentication required' }, 401);
        }
        if (urlStr.endsWith('/matches/40/innings/') && method === 'POST') {
          return jsonResponse({ detail: 'Admin role required' }, 403);
        }
        if (urlStr.endsWith('/matches/40/simulate/') && method === 'POST') {
          if (simErrorStatus === 409) {
            return jsonResponse(
              { detail: 'Simulation is already running for this match.' },
              409
            );
          }
          return jsonResponse({ detail: 'Not found' }, 404);
        }
        return jsonResponse({ detail: 'Not found' }, 404);
      })
    );

    const user = userEvent.setup();
    renderAt('/admin');

    expect(
      await screen.findByRole('heading', { name: /South Africa vs Pakistan/i })
    ).toBeInTheDocument();

    // 401 on Create Match
    await user.type(screen.getByLabelText(/Team A/i), 'Team X');
    await user.type(screen.getByLabelText(/Team B/i), 'Team Y');
    await user.type(screen.getByLabelText(/Venue/i), 'Dubai');
    await user.click(screen.getByRole('button', { name: /Create Match/i }));
    expect(
      await screen.findByText(/Authentication required \(401\)/i)
    ).toBeInTheDocument();

    // 403 on Start Innings
    await user.click(screen.getByRole('button', { name: /Start Innings/i }));
    expect(
      await screen.findByText(/Forbidden \(403\): Admin privileges are required/i)
    ).toBeInTheDocument();

    // 409 on Simulate
    await user.click(
      screen.getByRole('button', { name: /Run Match Simulation/i })
    );
    expect(
      await screen.findByText(/Simulation is already running for this match\./i)
    ).toBeInTheDocument();

    // 404 on Simulate
    simErrorStatus = 404;
    await user.click(
      screen.getByRole('button', { name: /Run Match Simulation/i })
    );
    expect(await screen.findByText(/Not found \(404\)/i)).toBeInTheDocument();
  });

  it('allows admin to record a single live ball delivery and refreshes scoreboard', async () => {
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'admin-refresh');
    setTokens({ access: 'admin-access', refresh: 'admin-refresh' });

    const innings1 = {
      id: 901,
      match: 50,
      innings_number: 1,
      batting_team: 'India',
      bowling_team: 'SL',
      total_runs: 0,
      wickets: 0,
      legal_balls: 0,
      overs: '0.0',
      run_rate: 0.0,
    };
    let currentMatch = {
      id: 50,
      team_a: 'India',
      team_b: 'SL',
      venue: 'Wankhede',
      status: 'live',
      start_time: '2026-12-27T10:00:00Z',
      current_innings: innings1,
      innings: [innings1],
    };

    const recordedPayloads = [];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (url, init = {}) => {
        const urlStr = String(url);
        const method = (init.method || 'GET').toUpperCase();
        if (urlStr.endsWith('/auth/me/')) return jsonResponse(ADMIN_USER);
        if (urlStr.endsWith('/matches/') && method === 'GET') {
          return jsonResponse([currentMatch]);
        }
        if (urlStr.endsWith('/matches/50/') && method === 'GET') {
          return jsonResponse(currentMatch);
        }
        if (urlStr.endsWith('/matches/50/balls/') && method === 'POST') {
          recordedPayloads.push(JSON.parse(init.body));
          const updatedInnings = {
            ...innings1,
            total_runs: 4,
            legal_balls: 1,
            overs: '0.1',
            run_rate: 24.0,
          };
          currentMatch = {
            ...currentMatch,
            current_innings: updatedInnings,
            innings: [updatedInnings],
          };
          return jsonResponse(
            {
              delivery: {
                id: 1,
                innings_number: 1,
                over_number: 0,
                ball_number: 1,
                runs: 4,
              },
            },
            201
          );
        }
        return jsonResponse({ detail: 'Not found' }, 404);
      })
    );

    const user = userEvent.setup();
    renderAt('/admin');

    expect(
      await screen.findByRole('heading', { name: /India vs SL/i })
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Four \(4\)/i }));
    await user.type(screen.getByLabelText(/Batsman/i), 'Virat Kohli');
    await user.click(screen.getByRole('button', { name: /Bowl Live Ball/i }));

    expect(
      await screen.findByText(/Recorded Inn 1 \(0\.1\) — live scoreboard & predictions updated\./i)
    ).toBeInTheDocument();
    expect(recordedPayloads[0]).toEqual({
      runs: 4,
      extra_type: 'none',
      is_wicket: false,
      batsman: 'Virat Kohli',
    });
    expect(await screen.findByText('4/0')).toBeInTheDocument();
  });
});
