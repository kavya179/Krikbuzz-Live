import { render, screen, waitFor } from '@testing-library/react';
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

function renderApp(initialEntries = ['/']) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <App />
    </MemoryRouter>
  );
}

describe('SportScore Cricket API Integration', () => {
  beforeEach(() => {
    clearTokens();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('displays real SportScore live and finished matches with attribution alongside local matches', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/health/')) {
        return Promise.resolve(jsonResponse({ status: 'ok' }));
      }
      if (target.includes('/matches/real/')) {
        return Promise.resolve(
          jsonResponse({
            provider: 'SportScore',
            attribution: 'Powered by SportScore',
            date: '2026-12-27',
            count: 2,
            matches: [
              {
                slug: 'australia-vs-new-zealand',
                home: 'Australia',
                away: 'New Zealand',
                home_score: '228/10',
                away_score: '109/3',
                home_innings: [{ runs: 228, wickets: 10, overs: '75.4', super_over: false }],
                away_innings: [{ runs: 109, wickets: 3, overs: '45', super_over: false }],
                status: 'live',
                status_text: 'End of day',
                time: '2026-12-25T23:30:00+00:00',
                competition: 'Test Series Australia vs New Zealand',
                result_text: '',
              },
              {
                slug: 'wellington-firebirds-vs-central-stags',
                home: 'Central Stags',
                away: 'Wellington Firebirds',
                home_score: '194/6',
                away_score: '67/10',
                home_innings: [{ runs: 194, wickets: 6, overs: '20', super_over: false }],
                away_innings: [{ runs: 67, wickets: 10, overs: '12.4', super_over: false }],
                status: 'completed',
                status_text: 'Finished',
                time: '2026-12-27T02:45:00+00:00',
                competition: 'Super Smash',
                result_text: 'Central Stags won by 127 runs',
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

    renderApp(['/']);

    expect(await screen.findByText('Powered by SportScore')).toBeInTheDocument();
    expect(screen.getByText('228/10 (75.4 ov)')).toBeInTheDocument();
    expect(screen.getByText('109/3 (45 ov)')).toBeInTheDocument();
    expect(screen.getByText('194/6 (20 ov)')).toBeInTheDocument();
    expect(screen.getByText('67/10 (12.4 ov)')).toBeInTheDocument();
    expect(screen.getByText('Central Stags won by 127 runs')).toBeInTheDocument();

    const realLink = screen.getByRole('link', { name: /australia/i });
    expect(realLink).toHaveAttribute(
      'href',
      '/matches/real/australia-vs-new-zealand'
    );
  });

  it('handles SportScore API failure gracefully with retry without breaking local matches', async () => {
    const user = userEvent.setup();
    let failRealOnce = true;

    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/health/')) {
        return Promise.resolve(jsonResponse({ status: 'ok' }));
      }
      if (target.includes('/matches/real/')) {
        if (failRealOnce) {
          failRealOnce = false;
          return Promise.resolve(
            jsonResponse(
              { detail: 'SportScore temporarily unavailable.' },
              503
            )
          );
        }
        return Promise.resolve(
          jsonResponse({
            provider: 'SportScore',
            attribution: 'Powered by SportScore',
            count: 1,
            matches: [
              {
                slug: 'pondicherry-vs-assam',
                home: 'Pondicherry',
                away: 'Assam',
                home_innings: [{ runs: 0, wickets: 0, overs: '0', super_over: false }],
                away_innings: [{ runs: 240, wickets: 10, overs: '50', super_over: false }],
                status: 'live',
                status_text: 'Innings break',
                competition: 'Vijay Hazare Trophy',
              },
            ],
          })
        );
      }
      if (target.endsWith('/matches/')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 9,
              team_a: 'Local XI',
              team_b: 'Sim XI',
              status: 'upcoming',
              venue: 'Local Ground',
              start_time: '2026-12-28T10:00:00Z',
              current_innings: null,
              innings: [],
            },
          ])
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/']);

    expect(
      await screen.findByText(/SportScore temporarily unavailable\./i)
    ).toBeInTheDocument();
    expect(screen.getByText('Local XI')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /refresh feed/i }));

    expect(await screen.findByText('240/10 (50 ov)')).toBeInTheDocument();
  });

  it('renders RealMatchDetailsPage with scorecard and does not fabricate missing ball-by-ball data', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/matches/real/australia-vs-new-zealand/')) {
        return Promise.resolve(
          jsonResponse({
            provider: 'SportScore',
            attribution: 'Powered by SportScore',
            match: {
              slug: 'australia-vs-new-zealand',
              home: 'Australia',
              away: 'New Zealand',
              home_innings: [{ runs: 228, wickets: 10, overs: '75.4' }],
              away_innings: [{ runs: 109, wickets: 3, overs: '45' }],
              status: 'live',
              status_text: 'End of day',
              competition: 'Test Series Australia vs New Zealand',
              venue: 'Melbourne Cricket Ground (MCG)',
              venue_city: 'Melbourne',
              scorecard: {
                innings: [
                  {
                    inning: 1,
                    batting_runs: 228,
                    extras: 21,
                    batting: [
                      {
                        name: 'Pat Cummins',
                        runs: 58,
                        balls: 125,
                        fours: 5,
                        sixes: 0,
                        out: true,
                        dismissal: 'b Rachin Ravindra',
                      },
                    ],
                    bowling: [
                      {
                        name: 'Rachin Ravindra',
                        overs: '9.4',
                        maidens: 3,
                        runs: 14,
                        wickets: 4,
                        econ: '1.45',
                      },
                    ],
                  },
                ],
              },
              balls: [],
              has_ball_by_ball: false,
            },
          })
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/matches/real/australia-vs-new-zealand']);

    expect(
      await screen.findByRole('heading', { name: /Australia vs New Zealand/i })
    ).toBeInTheDocument();
    expect(screen.getByText('Powered by SportScore')).toBeInTheDocument();
    expect(screen.getByText('Pat Cummins')).toBeInTheDocument();
    expect(screen.getByText('Rachin Ravindra')).toBeInTheDocument();
    await waitFor(() => {
      expect(
        screen.getByText(
          /Ball-by-ball commentary is unavailable from SportScore for this match\./i
        )
      ).toBeInTheDocument();
    });
    expect(screen.getByRole('heading', { name: /Predict the Next Delivery/i })).toBeInTheDocument();
    expect(screen.getByText(/so next-ball predictions are disabled/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'No-ball' })).toBeDisabled();
  });

  it('renders provider ball-by-ball deliveries on RealMatchDetailsPage when supplied', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const target = String(url);
      if (target.endsWith('/matches/real/wellington-firebirds-vs-central-stags/')) {
        return Promise.resolve(
          jsonResponse({
            provider: 'SportScore',
            attribution: 'Powered by SportScore',
            match: {
              slug: 'wellington-firebirds-vs-central-stags',
              home: 'Central Stags',
              away: 'Wellington Firebirds',
              home_innings: [{ runs: 194, wickets: 6, overs: '20' }],
              away_innings: [{ runs: 67, wickets: 10, overs: '12.4' }],
              status: 'completed',
              status_text: 'Finished',
              result_text: 'Central Stags won by 127 runs',
              competition: 'Super Smash',
              scorecard: null,
              has_ball_by_ball: true,
              balls: [
                { inning: 1, team: 'Central Stags', over: 1, ball: 1, runs: 1, extra: '' },
                { inning: 1, team: 'Central Stags', over: 1, ball: 2, runs: 4, extra: 'LB' },
              ],
            },
          })
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/matches/real/wellington-firebirds-vs-central-stags']);

    expect(
      await screen.findByText('Central Stags won by 127 runs')
    ).toBeInTheDocument();
    expect(screen.getByText('Inn 1 • 1.2')).toBeInTheDocument();
    expect(screen.getByText('LB')).toBeInTheDocument();
    expect(screen.getByText('4 runs')).toBeInTheDocument();
  });
});
