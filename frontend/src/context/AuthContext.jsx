import { createContext, useContext, useEffect, useState } from 'react';
import {
  clearAuthSession,
  clearSessionNotice,
  fetchCurrentUser,
  getAccessToken,
  getSessionNotice,
  getStoredUser,
  subscribeAuthSession,
} from '../services/apiClient';

export const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [session, setSession] = useState(() => ({
    token: getAccessToken(),
    user: getStoredUser(),
    sessionNotice: getSessionNotice(),
  }));
  const [loadingUser, setLoadingUser] = useState(() => Boolean(getAccessToken()));

  useEffect(() => {
    const unsubscribe = subscribeAuthSession((nextSession) => {
      setSession(nextSession);
    });
    return unsubscribe;
  }, []);

  useEffect(() => {
    let active = true;
    const token = getAccessToken();
    if (!token) {
      setLoadingUser(false);
      return undefined;
    }

    setLoadingUser(true);
    fetchCurrentUser()
      .catch((error) => {
        if (!error?.isNetworkError || !getStoredUser()) {
          clearAuthSession(
            error?.status === 401
              ? 'Your session has expired or is invalid. Please log in again.'
              : ''
          );
        }
      })
      .finally(() => {
        if (active) {
          setLoadingUser(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  const value = {
    token: session.token,
    user: session.user,
    isAuthenticated: Boolean(session.token && session.user),
    loadingUser,
    sessionNotice: session.sessionNotice || '',
    clearSessionNotice,
    signOut: () => clearAuthSession(''),
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuthContext() {
  return useContext(AuthContext);
}
