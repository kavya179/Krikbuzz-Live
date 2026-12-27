import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { clearTokens, getAccessToken, getRefreshToken } from '../services/api';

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

describe('Frontend Authentication Integration', () => {
  beforeEach(() => {
    clearTokens();
    window.sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it('signs up via POST /api/auth/signup/, stores tokens, updates navbar, and redirects', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (String(url).endsWith('/auth/signup/')) {
        return Promise.resolve(
          jsonResponse(
            {
              access: 'access-jwt-123',
              refresh: 'refresh-jwt-456',
              user: {
                id: 1,
                name: 'Virat Fan',
                email: 'fan@example.com',
                role: 'fan',
              },
            },
            201
          )
        );
      }
      if (String(url).endsWith('/health/')) {
        return Promise.resolve(jsonResponse({ status: 'ok' }));
      }
      if (String(url).includes('/matches/')) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/signup']);

    await user.type(screen.getByLabelText(/full name/i), 'Virat Fan');
    await user.type(screen.getByLabelText(/^email$/i), 'fan@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'CricketFan#2026');
    await user.click(screen.getByRole('button', { name: /sign up/i }));

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /live cricket scores/i })
      ).toBeInTheDocument();
    });

    const signupCall = fetchMock.mock.calls.find(([u]) =>
      String(u).endsWith('/auth/signup/')
    );
    expect(signupCall).toBeTruthy();
    expect(JSON.parse(signupCall[1].body)).toEqual({
      name: 'Virat Fan',
      email: 'fan@example.com',
      password: 'CricketFan#2026',
    });

    expect(getAccessToken()).toBe('access-jwt-123');
    expect(getRefreshToken()).toBe('refresh-jwt-456');
    expect(
      screen.getByText('Account created successfully. Welcome, Virat Fan!')
    ).toBeInTheDocument();
    expect(screen.getByText('Virat Fan')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /logout/i })).toBeInTheDocument();
  });

  it('displays backend validation errors on signup failure', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (String(url).endsWith('/auth/signup/')) {
        return Promise.resolve(
          jsonResponse(
            { email: ['A user with this email already exists.'] },
            400
          )
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/signup']);

    await user.type(screen.getByLabelText(/full name/i), 'Virat Fan');
    await user.type(screen.getByLabelText(/^email$/i), 'fan@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'CricketFan#2026');
    await user.click(screen.getByRole('button', { name: /sign up/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        'A user with this email already exists.'
      );
    });
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
  });

  it('logs in via POST /api/auth/login/, shows user info, and logs out cleanly', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (String(url).endsWith('/auth/login/')) {
        return Promise.resolve(
          jsonResponse({
            access: 'login-access-token',
            refresh: 'login-refresh-token',
            user: {
              id: 2,
              name: 'Rohit Fan',
              email: 'rohit@example.com',
              role: 'fan',
            },
          })
        );
      }
      if (String(url).endsWith('/health/')) {
        return Promise.resolve(jsonResponse({ status: 'ok' }));
      }
      if (String(url).includes('/matches/')) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/login']);

    await user.type(screen.getByLabelText(/^email$/i), 'rohit@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'CricketFan#2026');
    await user.click(screen.getByRole('button', { name: /^login$/i }));

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /live cricket scores/i })
      ).toBeInTheDocument();
    });

    const loginCall = fetchMock.mock.calls.find(([u]) =>
      String(u).endsWith('/auth/login/')
    );
    expect(loginCall).toBeTruthy();
    expect(JSON.parse(loginCall[1].body)).toEqual({
      email: 'rohit@example.com',
      password: 'CricketFan#2026',
    });

    expect(
      screen.getByText('Signed in successfully. Welcome back, Rohit Fan!')
    ).toBeInTheDocument();
    expect(screen.getByText('Rohit Fan')).toBeInTheDocument();
    expect(getAccessToken()).toBe('login-access-token');
    expect(getRefreshToken()).toBe('login-refresh-token');

    await user.click(screen.getByRole('button', { name: /logout/i }));

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /welcome back/i })
      ).toBeInTheDocument();
    });

    expect(screen.getByText('You have been logged out.')).toBeInTheDocument();

    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
    expect(screen.queryByRole('button', { name: /logout/i })).not.toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: /login/i }).length).toBeGreaterThan(0);
  });

  it('shows API error on invalid login credentials', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (String(url).endsWith('/auth/login/')) {
        return Promise.resolve(
          jsonResponse({ detail: 'Invalid email or password.' }, 401)
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/login']);

    await user.type(screen.getByLabelText(/^email$/i), 'wrong@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'WrongPass#99');
    await user.click(screen.getByRole('button', { name: /^login$/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        'Invalid email or password.'
      );
    });
    expect(getAccessToken()).toBeNull();
  });

  it('redirects unauthenticated users from protected route to /login and returns after login', async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (String(url).endsWith('/auth/login/')) {
        return Promise.resolve(
          jsonResponse({
            access: 'protected-access',
            refresh: 'protected-refresh',
            user: {
              id: 3,
              name: 'MS Fan',
              email: 'ms@example.com',
              role: 'fan',
            },
          })
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/profile']);

    // Unauthenticated access redirects to /login
    expect(
      screen.getByRole('heading', { name: /welcome back/i })
    ).toBeInTheDocument();

    // Logging in returns user to /profile
    await user.type(screen.getByLabelText(/^email$/i), 'ms@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'CricketFan#2026');
    await user.click(screen.getByRole('button', { name: /^login$/i }));

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'MS Fan' })
      ).toBeInTheDocument();
    });
    expect(screen.getByText('ms@example.com')).toBeInTheDocument();
  });

  it('restores session on mount using stored refresh token and /api/auth/me/', async () => {
    window.sessionStorage.setItem('krikbuzz_refresh_token', 'saved-refresh');

    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (String(url).endsWith('/auth/token/refresh/')) {
        return Promise.resolve(jsonResponse({ access: 'restored-access' }));
      }
      if (String(url).endsWith('/auth/me/')) {
        return Promise.resolve(
          jsonResponse({
            id: 4,
            name: 'Restored User',
            email: 'restored@example.com',
            role: 'fan',
          })
        );
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/profile']);

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Restored User' })
      ).toBeInTheDocument();
    });
    expect(getAccessToken()).toBe('restored-access');
  });
});
