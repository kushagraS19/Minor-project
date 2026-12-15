import { useAuthContext } from '../context/AuthContext';

export function useAuthSession() {
  const context = useAuthContext();
  if (!context) {
    throw new Error('useAuthSession must be used within an AuthProvider.');
  }
  return context;
}
