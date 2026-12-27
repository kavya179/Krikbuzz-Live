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

const MATCH_FIXTURE = {
  id: 12,
  team_a: 'India',
  team_b: 'Australia',
  status: 'live',
  venue: 'MCG',
  start_time: '2026-12-25T14:00:00Z',
  current_innings: {
    id: 3,
    match: 12,
    innings_number: 1,
    batting_team: 'India',
    bowling_team: 'Australia',
    total_runs: 10,
    wickets: 0,
    legal_balls: 5,
    overs: '0.5',
    run_rate: 12.0,
  },
  innings: [
    {
      id: 3,
      match: 12,
      innings_number: 1,
      batting_team: 'India',
      bowling_team: 'Australia',
      total_runs: 10,
      wickets: 0,
      legal_balls: 5,
      overs: '0.5',
      run_rate: 12.0,
    },
  ],
};

function renderMatch(initialPath = '/matches/12') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>
  );
}

describe('Phase 9.2: Fan Features Integration', () => {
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

  it('submits over prediction for fan, locks on live ball, and refreshes leaderboard after completed over', async () => {
    const user = userEvent.setup();
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'fan-refresh');
    setTokens({ access: 'fan-access', refresh: 'fan-refresh' });

    let leaderboardCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation((url, init = {}) => {
      const target = String(url);
      if (target.endsWith('/auth/me/')) {
        return Promise.resolve(
          jsonResponse({ id: 2, name: 'Fan Bravo', email: 'fan@example.com', role: 'fan' })
        );
      }
      if (target.endsWith('/matches/12/')) {
        return Promise.resolve(jsonResponse(MATCH_FIXTURE));
      }
      if (target.includes('/matches/12/balls/')) {
        return Promise.resolve(jsonResponse([]));
      }
      if (target.endsWith('/matches/12/leaderboard/')) {
        leaderboardCalls += 1;
        if (leaderboardCalls === 1) {
          return Promise.resolve(jsonResponse({ match_id: 12, leaderboard: [] }));
        }
        return Promise.resolve(
          jsonResponse({
            match_id: 12,
            leaderboard: [
              {
                rank: 1,
                user_id: 2,
                name: 'Fan Bravo',
                total_points: 10,
                scored_predictions: 1,
                exact_hits: 1,
                updated_at: '2026-12-25T14:05:00Z',
              },
            ],
          })
        );
      }
      if (target.endsWith('/matches/12/predictions/') && (init.method || 'GET') === 'GET') {
        return Promise.resolve(jsonResponse([]));
      }
      if (target.endsWith('/matches/12/predictions/') && init.method === 'POST') {
        const body = JSON.parse(init.body);
        expect(body).toEqual({
          innings_id: 3,
          over_number: 1,
          predicted_bucket: '11+',
        });
        return Promise.resolve(
          jsonResponse(
            {
              id: 55,
              match: 12,
              innings: 3,
              innings_number: 1,
              over_number: 1,
              predicted_bucket: '11+',
              is_locked: false,
              is_scored: false,
              actual_runs: null,
              actual_bucket: null,
              points_awarded: 0,
              created_at: '2026-12-25T14:02:00Z',
              scored_at: null,
            },
            201
          )
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderMatch();

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'India vs Australia' })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('tab', { name: /predictions & leaderboard/i }));

    await waitFor(() => {
      expect(screen.getByText(/no leaderboard scores yet/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /11\+/i }));
    await user.click(screen.getByRole('button', { name: /submit prediction \(11\+\)/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/prediction "11\+" submitted for over 2/i)
      ).toBeInTheDocument();
    });

    // Complete Over 1 via live match WebSocket -> leaderboard automatically refreshes
    const matchWs = MockWebSocket.instances.find((ws) =>
      ws.url.includes('matchId=12')
    );
    expect(matchWs).toBeTruthy();

    act(() => {
      matchWs.open();
      matchWs.emitMessage({
        type: 'ball',
        seq: 6,
        delivery: {
          id: 206,
          innings: 3,
          innings_number: 1,
          sequence_number: 6,
          over_number: 0,
          ball_number: 6,
          runs: 1,
          extras: 0,
          extra_type: 'none',
          is_legal_delivery: true,
          is_wicket: false,
          wicket_details: null,
          commentary: 'End of over.',
          timestamp: '2026-12-25T14:04:00Z',
        },
        scoreboard: {
          match_id: 12,
          status: 'live',
          current_innings_id: 3,
          innings_id: 3,
          innings_number: 1,
          batting_team: 'India',
          bowling_team: 'Australia',
          total_runs: 11,
          wickets: 0,
          legal_balls: 6,
          overs: '1.0',
          run_rate: 11.0,
        },
      });
    });

    await waitFor(() => {
      expect(screen.getByText('#1')).toBeInTheDocument();
      expect(screen.getByText('10')).toBeInTheDocument();
    });
  });

  it('loads chat history, receives real-time WebSocket messages, and handles 422/429/503 errors', async () => {
    const user = userEvent.setup();
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'fan-refresh');
    setTokens({ access: 'fan-access', refresh: 'fan-refresh' });

    let postAttempt = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation((url, init = {}) => {
      const target = String(url);
      if (target.endsWith('/auth/me/')) {
        return Promise.resolve(
          jsonResponse({ id: 2, name: 'Chat Fan', email: 'fan@example.com', role: 'fan' })
        );
      }
      if (target.endsWith('/matches/12/')) {
        return Promise.resolve(jsonResponse(MATCH_FIXTURE));
      }
      if (target.includes('/matches/12/balls/')) {
        return Promise.resolve(jsonResponse([]));
      }
      if (target.endsWith('/matches/12/chat/') && (init.method || 'GET') === 'GET') {
        return Promise.resolve(
          jsonResponse([
            {
              id: 1,
              match: 12,
              user: { id: 9, name: 'Earlier Fan' },
              text: 'Exciting match!',
              created_at: '2026-12-25T14:00:00Z',
            },
          ])
        );
      }
      if (target.endsWith('/matches/12/chat/') && init.method === 'POST') {
        postAttempt += 1;
        if (postAttempt === 1) {
          return Promise.resolve(
            jsonResponse(
              {
                id: 2,
                match: 12,
                user: { id: 2, name: 'Chat Fan' },
                text: 'Go India!',
                created_at: '2026-12-25T14:01:00Z',
              },
              201
            )
          );
        }
        if (postAttempt === 2) {
          return Promise.resolve(
            jsonResponse(
              {
                detail: 'Message rejected by content moderation.',
                reason: 'Abusive language',
              },
              422
            )
          );
        }
        if (postAttempt === 3) {
          return Promise.resolve(
            jsonResponse(
              { detail: 'Rate limit exceeded. Maximum 5 messages allowed per 10 seconds.' },
              429
            )
          );
        }
        return Promise.resolve(
          jsonResponse(
            { detail: 'Content moderation service is temporarily unavailable.' },
            503
          )
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderMatch();

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'India vs Australia' })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('tab', { name: /live chat/i }));

    await waitFor(() => {
      expect(screen.getByText('Exciting match!')).toBeInTheDocument();
    });

    const chatWs = MockWebSocket.instances.find((ws) =>
      ws.url.includes('/ws/chat/12/')
    );
    expect(chatWs).toBeTruthy();
    expect(chatWs.url).toContain('token=fan-access');

    act(() => {
      chatWs.open();
    });
    expect(screen.getByText('Chat Connected')).toBeInTheDocument();

    const input = screen.getByLabelText(/chat message/i);

    // 1. Send approved message (and confirm WS duplicate doesn't create two rows)
    await user.type(input, 'Go India!');
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByText('Go India!')).toBeInTheDocument();
    });

    act(() => {
      chatWs.emitMessage({
        type: 'chat_message',
        id: 2,
        match: 12,
        user: { id: 2, name: 'Chat Fan' },
        text: 'Go India!',
        created_at: '2026-12-25T14:01:00Z',
      });
      chatWs.emitMessage({
        type: 'chat_message',
        id: 3,
        match: 12,
        user: { id: 7, name: 'Other Fan' },
        text: 'What a shot!',
        created_at: '2026-12-25T14:02:00Z',
      });
    });
    expect(screen.getAllByText('Go India!')).toHaveLength(1);
    expect(screen.getByText('What a shot!')).toBeInTheDocument();

    // 2. 422 Moderation error
    await user.type(input, 'bad words');
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        /message rejected by content moderation.*abusive language/i
      );
    });

    // 3. 429 Rate limit error
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/rate limit exceeded/i);
    });

    // 4. 503 Unavailable error
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/temporarily unavailable/i);
    });
  });

  it('requires authentication for Ask the Match and displays answers or Gemini errors', async () => {
    const user = userEvent.setup();
    let askAttempt = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation((url, init = {}) => {
      const target = String(url);
      if (target.endsWith('/auth/me/')) {
        return Promise.resolve(
          jsonResponse({ id: 2, name: 'Fan User', email: 'fan@example.com', role: 'fan' })
        );
      }
      if (target.endsWith('/matches/12/')) {
        return Promise.resolve(jsonResponse(MATCH_FIXTURE));
      }
      if (target.includes('/matches/12/balls/')) {
        return Promise.resolve(jsonResponse([]));
      }
      if (target.endsWith('/matches/12/ask/') && init.method === 'POST') {
        askAttempt += 1;
        if (askAttempt === 1) {
          return Promise.resolve(
            jsonResponse({ answer: 'India are 10/0 in 0.5 overs at MCG.' })
          );
        }
        return Promise.resolve(
          jsonResponse({ detail: 'AI match assistant is temporarily unavailable.' }, 503)
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    // Unauthenticated view shows login prompt
    const { unmount } = renderMatch();
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'India vs Australia' })).toBeInTheDocument();
    });
    await user.click(screen.getByRole('tab', { name: /ask the match/i }));
    expect(screen.getByText(/log in to ask ai questions/i)).toBeInTheDocument();
    unmount();

    // Authenticated view submits question and displays answer / 503 error
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'fan-refresh');
    setTokens({ access: 'fan-access', refresh: 'fan-refresh' });

    renderMatch();
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'India vs Australia' })).toBeInTheDocument();
    });
    await user.click(screen.getByRole('tab', { name: /ask the match/i }));

    const qInput = screen.getByLabelText(/ask a question/i);
    await user.type(qInput, 'What is the current score?');
    await user.click(screen.getByRole('button', { name: /ask match/i }));

    await waitFor(() => {
      expect(
        screen.getByText('India are 10/0 in 0.5 overs at MCG.')
      ).toBeInTheDocument();
    });

    await user.type(qInput, 'Who is the umpire?');
    await user.click(screen.getByRole('button', { name: /ask match/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/temporarily unavailable/i);
    });
  });
});
