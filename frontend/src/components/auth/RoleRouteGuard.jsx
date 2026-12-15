import { Navigate } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';

export function RoleRouteGuard({ allowedRoles, redirectTo = '/app/projects', children }) {
  const { user, isAuthenticated, loadingUser } = useAuthSession();

  if (loadingUser) {
    return null;
  }

  if (isAuthenticated && Array.isArray(allowedRoles) && !allowedRoles.includes(user?.role)) {
    return <Navigate to={redirectTo} replace />;
  }

  return children;
}
