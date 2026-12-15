import { useEffect, useState } from 'react';
import {
  clearAuthSession,
  fetchCurrentUser,
  getAccessToken,
  getStoredUser,
  subscribeAuthSession,
} from '../services/apiClient';

export function useAuthSession() {
  const [session, setSession] = useState(() => ({
    token: getAccessToken(),
    user: getStoredUser(),
  }));
  const [loadingUser, setLoadingUser] = useState(Boolean(getAccessToken() && !getStoredUser()));

  useEffect(() => {
    const unsubscribe = subscribeAuthSession((nextSession) => {
      setSession(nextSession);
    });
    return unsubscribe;
  }, []);

  useEffect(() => {
    let active = true;
    if (session.token && !session.user) {
      setLoadingUser(true);
      fetchCurrentUser()
        .catch(() => {
          // Invalid/expired tokens are cleared cleanly in apiRequest
        })
        .finally(() => {
          if (active) setLoadingUser(false);
        });
    } else {
      setLoadingUser(false);
    }
    return () => {
      active = false;
    };
  }, [session.token, session.user]);

  return {
    token: session.token,
    user: session.user,
    isAuthenticated: Boolean(session.token && session.user),
    loadingUser,
    signOut: clearAuthSession,
  };
}
