import { Navigate, useLocation } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import { getDefaultRouteForRole } from '../../services/apiClient';

export function RoleRouteGuard({
  allowedRoles = null,
  redirectTo = null,
  children,
}) {
  const location = useLocation();
  const { user, isAuthenticated, loadingUser } = useAuthSession();

  if (loadingUser) {
    return null;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  if (Array.isArray(allowedRoles) && !allowedRoles.includes(user?.role)) {
    const fallback = redirectTo || getDefaultRouteForRole(user?.role);
    return <Navigate to={fallback} replace />;
  }

  return children;
}
