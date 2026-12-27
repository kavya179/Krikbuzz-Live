const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api';

const WS_BASE_URL =
  import.meta.env.VITE_WS_BASE_URL ||
  API_BASE_URL.replace(/^http/, 'ws').replace(/\/api\/?$/, '/ws');

const REFRESH_TOKEN_KEY = 'krikbuzz_refresh_token';

// Access token stays in memory; refresh token persists in sessionStorage for the current tab session.
let accessToken = null;
let refreshInFlight = null;

export class ApiError extends Error {
  constructor(message, { status = 0, fieldErrors = {}, data = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.fieldErrors = fieldErrors;
    this.data = data;
  }
}

export function getAccessToken() {
  return accessToken;
}

export function getRefreshToken() {
  try {
    return window.sessionStorage.getItem(REFRESH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setTokens({ access, refresh } = {}) {
  if (typeof access === 'string') {
    accessToken = access;
  }
  if (typeof refresh === 'string') {
    try {
      window.sessionStorage.setItem(REFRESH_TOKEN_KEY, refresh);
    } catch {
      // Ignore storage errors in restricted environments.
    }
  }
}

export function clearTokens() {
  accessToken = null;
  try {
    window.sessionStorage.removeItem(REFRESH_TOKEN_KEY);
  } catch {
    // Ignore storage errors in restricted environments.
  }
}

function parseErrorPayload(data, status) {
  if (!data || typeof data !== 'object') {
    return {
      message: `Request failed (${status}).`,
      fieldErrors: {},
    };
  }

  const fieldErrors = {};
  for (const [key, value] of Object.entries(data)) {
    if (key === 'detail' || key === 'non_field_errors') continue;
    if (Array.isArray(value) && value.length > 0) {
      fieldErrors[key] = String(value[0]);
    } else if (typeof value === 'string') {
      fieldErrors[key] = value;
    }
  }

  let message = '';
  if (typeof data.detail === 'string') {
    message = data.detail;
  } else if (Array.isArray(data.non_field_errors) && data.non_field_errors.length > 0) {
    message = String(data.non_field_errors[0]);
  } else {
    const firstFieldError = Object.values(fieldErrors)[0];
    message = firstFieldError || `Request failed (${status}).`;
  }

  return { message, fieldErrors };
}

export async function refreshAccessToken() {
  const refresh = getRefreshToken();
  if (!refresh) {
    throw new ApiError('No refresh token available.', { status: 401 });
  }

  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const data = await apiRequest('/auth/token/refresh/', {
          method: 'POST',
          body: { refresh },
          auth: false,
        });
        if (!data?.access) {
          throw new ApiError('Failed to refresh session.', { status: 401 });
        }
        setTokens({ access: data.access, refresh: data.refresh });
        return data.access;
      } catch (err) {
        clearTokens();
        throw err;
      } finally {
        refreshInFlight = null;
      }
    })();
  }

  return refreshInFlight;
}

export async function apiRequest(
  path,
  { method = 'GET', body, auth = true, signal, _retried = false } = {}
) {
  const headers = {
    Accept: 'application/json',
  };

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  if (auth && accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (err) {
    if (err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError('Unable to reach the server. Please check your connection.');
  }

  if (response.status === 401 && auth && !_retried && getRefreshToken()) {
    await refreshAccessToken();
    return apiRequest(path, { method, body, auth, signal, _retried: true });
  }

  const contentType = response.headers.get('content-type') || '';
  const data = contentType.includes('application/json')
    ? await response.json().catch(() => null)
    : null;

  if (!response.ok) {
    const { message, fieldErrors } = parseErrorPayload(data, response.status);
    throw new ApiError(message, { status: response.status, fieldErrors, data });
  }

  return data;
}

export function checkBackendHealth(signal) {
  return apiRequest('/health/', { auth: false, signal });
}

export function signupUser({ name, email, password }) {
  return apiRequest('/auth/signup/', {
    method: 'POST',
    body: { name, email, password },
    auth: false,
  });
}

export function loginUser({ email, password }) {
  return apiRequest('/auth/login/', {
    method: 'POST',
    body: { email, password },
    auth: false,
  });
}

export function fetchCurrentUser(signal) {
  return apiRequest('/auth/me/', {
    method: 'GET',
    auth: true,
    signal,
  });
}

export function updateCurrentUser({ name }) {
  return apiRequest('/auth/me/', {
    method: 'PATCH',
    body: { name },
    auth: true,
  });
}

export function fetchMatches({ status, signal } = {}) {
  const query = status ? `?status=${encodeURIComponent(status)}` : '';
  return apiRequest(`/matches/${query}`, {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function fetchRealMatches({ status, date, signal } = {}) {
  const params = new URLSearchParams();
  if (status) params.set('status', status);
  if (date) params.set('date', date);
  const query = params.toString() ? `?${params.toString()}` : '';
  return apiRequest(`/matches/real/${query}`, {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function fetchRealMatchDetail(slug, signal) {
  return apiRequest(`/matches/real/${encodeURIComponent(slug)}/`, {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function fetchMatchDetail(matchId, signal) {
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/`, {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function fetchMatchBalls(matchId, { since = 0, signal } = {}) {
  return apiRequest(
    `/matches/${encodeURIComponent(matchId)}/balls/?since=${encodeURIComponent(since)}`,
    {
      method: 'GET',
      auth: false,
      signal,
    }
  );
}

export function buildMatchWebSocketUrl(matchId, since = 0) {
  const base = WS_BASE_URL.replace(/\/+$/, '');
  return `${base}?matchId=${encodeURIComponent(matchId)}&since=${encodeURIComponent(since)}`;
}

export function buildChatWebSocketUrl(matchId, token = accessToken) {
  const base = WS_BASE_URL.replace(/\/ws\/?$/, '').replace(/\/+$/, '');
  const url = `${base}/ws/chat/${encodeURIComponent(matchId)}/`;
  return token ? `${url}?token=${encodeURIComponent(token)}` : url;
}

export function fetchMatchPredictions(matchId, signal) {
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/predictions/`, {
    method: 'GET',
    auth: true,
    signal,
  });
}

export function submitMatchPrediction(
  matchId,
  { predicted_bucket, over_number, innings_id }
) {
  const body = { predicted_bucket };
  if (over_number !== undefined && over_number !== null) {
    body.over_number = over_number;
  }
  if (innings_id !== undefined && innings_id !== null) {
    body.innings_id = innings_id;
  }
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/predictions/`, {
    method: 'POST',
    body,
    auth: true,
  });
}

export function fetchMatchLeaderboard(matchId, signal) {
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/leaderboard/`, {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function fetchNextBallPredictions(matchId, signal) {
  return apiRequest(
    `/matches/${encodeURIComponent(matchId)}/next-ball-predictions/`,
    {
      method: 'GET',
      auth: true,
      signal,
    }
  );
}

export function submitNextBallPrediction(
  matchId,
  { predicted_outcome, target_sequence_number, innings_id }
) {
  const body = { predicted_outcome };
  if (target_sequence_number !== undefined && target_sequence_number !== null) {
    body.target_sequence_number = target_sequence_number;
  }
  if (innings_id !== undefined && innings_id !== null) {
    body.innings_id = innings_id;
  }
  return apiRequest(
    `/matches/${encodeURIComponent(matchId)}/next-ball-predictions/`,
    {
      method: 'POST',
      body,
      auth: true,
    }
  );
}

export function fetchGlobalLeaderboard(signal) {
  return apiRequest('/predictions/leaderboard/', {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function fetchMyPredictionSummary(signal) {
  return apiRequest('/predictions/me/', {
    method: 'GET',
    auth: true,
    signal,
  });
}

export function fetchMatchSummary(matchId, signal) {
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/summary/`, {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function refreshMatchSummary(matchId) {
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/summary/`, {
    method: 'POST',
    auth: true,
  });
}

export function fetchMatchChat(matchId, signal) {
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/chat/`, {
    method: 'GET',
    auth: false,
    signal,
  });
}

export function sendMatchChatMessage(matchId, { text }) {
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/chat/`, {
    method: 'POST',
    body: { text },
    auth: true,
  });
}

export function askMatchQuestion(matchId, { question, history = [] }) {
  const body = { question };
  if (Array.isArray(history) && history.length > 0) {
    body.history = history;
  }
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/ask/`, {
    method: 'POST',
    body,
    auth: true,
  });
}

export function askRealMatchQuestion(slug, { question, history = [] }) {
  const body = { question };
  if (Array.isArray(history) && history.length > 0) {
    body.history = history;
  }
  return apiRequest(`/matches/real/${encodeURIComponent(slug)}/ask/`, {
    method: 'POST',
    body,
    auth: true,
  });
}

export function createMatch({ team_a, team_b, status = 'upcoming', venue, start_time }) {
  return apiRequest('/matches/', {
    method: 'POST',
    body: { team_a, team_b, status, venue, start_time },
    auth: true,
  });
}

export function createMatchInnings(
  matchId,
  { batting_team, bowling_team, innings_number }
) {
  const body = { batting_team, bowling_team };
  if (innings_number !== undefined && innings_number !== null && innings_number !== '') {
    body.innings_number = Number(innings_number);
  }
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/innings/`, {
    method: 'POST',
    body,
    auth: true,
  });
}

export function simulateMatch(
  matchId,
  { overs_per_innings = 2, seed = null } = {}
) {
  const body = { overs_per_innings: Number(overs_per_innings) };
  if (seed !== null && seed !== undefined && seed !== '') {
    body.seed = Number(seed);
  }
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/simulate/`, {
    method: 'POST',
    body,
    auth: true,
  });
}

export function recordMatchBall(
  matchId,
  {
    runs = 0,
    extras,
    extra_type = 'none',
    is_wicket = false,
    batsman = '',
    bowler = '',
    commentary = '',
  } = {}
) {
  const body = {
    runs: Number(runs),
    extra_type,
    is_wicket: Boolean(is_wicket),
  };
  if (extras !== undefined) {
    body.extras = Number(extras);
  }
  if (batsman && batsman.trim()) {
    body.batsman = batsman.trim();
  }
  if (bowler && bowler.trim()) {
    body.bowler = bowler.trim();
  }
  if (commentary && commentary.trim()) {
    body.commentary = commentary.trim();
  }
  return apiRequest(`/matches/${encodeURIComponent(matchId)}/balls/`, {
    method: 'POST',
    body,
    auth: true,
  });
}

export { API_BASE_URL, WS_BASE_URL };
