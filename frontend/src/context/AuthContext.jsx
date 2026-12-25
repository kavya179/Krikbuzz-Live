import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  clearTokens,
  fetchCurrentUser,
  getAccessToken,
  getRefreshToken,
  loginUser,
  refreshAccessToken,
  setTokens,
  signupUser,
  updateCurrentUser,
} from '../services/api';
import { AuthContext } from './useAuth';

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [isInitializing, setIsInitializing] = useState(() => Boolean(getRefreshToken()));
  const [flashMessage, setFlashMessage] = useState('');

  useEffect(() => {
    const refresh = getRefreshToken();
    if (!refresh) {
      return undefined;
    }

    const controller = new AbortController();

    async function restoreSession() {
      try {
        if (!getAccessToken()) {
          await refreshAccessToken();
        }
        const profile = await fetchCurrentUser(controller.signal);
        setUser(profile);
      } catch (err) {
        if (err.name === 'AbortError') return;
        clearTokens();
        setUser(null);
      } finally {
        if (!controller.signal.aborted) {
          setIsInitializing(false);
        }
      }
    }

    restoreSession();

    return () => controller.abort();
  }, []);

  const clearFlashMessage = useCallback(() => {
    setFlashMessage('');
  }, []);

  const login = useCallback(async ({ email, password }) => {
    const data = await loginUser({ email, password });
    setTokens({ access: data.access, refresh: data.refresh });
    setUser(data.user);
    setFlashMessage(`Signed in successfully. Welcome back, ${data.user.name}!`);
    return data.user;
  }, []);

  const signup = useCallback(async ({ name, email, password }) => {
    const data = await signupUser({ name, email, password });
    setTokens({ access: data.access, refresh: data.refresh });
    setUser(data.user);
    setFlashMessage(`Account created successfully. Welcome, ${data.user.name}!`);
    return data.user;
  }, []);

  const logout = useCallback(() => {
    clearTokens();
    setUser(null);
    setFlashMessage('You have been logged out.');
  }, []);

  const updateProfile = useCallback(async ({ name }) => {
    const updated = await updateCurrentUser({ name });
    setUser(updated);
    return updated;
  }, []);

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isInitializing,
      flashMessage,
      clearFlashMessage,
      login,
      signup,
      logout,
      updateProfile,
    }),
    [
      user,
      isInitializing,
      flashMessage,
      clearFlashMessage,
      login,
      signup,
      logout,
      updateProfile,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
