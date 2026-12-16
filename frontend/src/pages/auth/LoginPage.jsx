import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { AuthLayout } from '../../components/auth/AuthLayout';
import { Button } from '../../components/ui/Button';
import { TextInput } from '../../components/ui/Input';
import { PasswordInput } from '../../components/ui/PasswordInput';
import { useAuthSession } from '../../hooks/useAuthSession';
import { getDefaultRouteForRole, loginUser } from '../../services/apiClient';
import { validateEmail, validatePassword } from '../../utils/authValidation';
import './AuthPages.css';

export function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, isAuthenticated, loadingUser, sessionNotice, clearSessionNotice } = useAuthSession();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(true);
  const [errors, setErrors] = useState({});
  const [submitError, setSubmitError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  if (loadingUser) {
    return null;
  }

  if (isAuthenticated) {
    return <Navigate to={getDefaultRouteForRole(user?.role)} replace />;
  }

  function clearFieldError(field) {
    setSubmitError('');
    if (sessionNotice) clearSessionNotice();
    setErrors((prev) => {
      if (!prev[field]) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const nextErrors = {};
    const emailError = validateEmail(email);
    const passwordError = validatePassword(password, { requireMinLength: false });

    if (emailError) nextErrors.email = emailError;
    if (passwordError) nextErrors.password = passwordError;

    setErrors(nextErrors);
    setSubmitError('');
    if (sessionNotice) clearSessionNotice();
    if (Object.keys(nextErrors).length > 0) {
      return;
    }

    setSubmitting(true);
    try {
      const { user: loggedInUser } = await loginUser({
        email: email.trim(),
        password,
        rememberMe,
      });
      const requestedFrom = location.state?.from?.pathname;
      const fallbackRoute = getDefaultRouteForRole(loggedInUser?.role);
      const isValidEngineerRoute =
        requestedFrom &&
        (requestedFrom.startsWith('/app/projects') || requestedFrom.startsWith('/app/evidence'));
      let destination = fallbackRoute;
      if (loggedInUser?.role === 'super_admin') {
        destination =
          requestedFrom && requestedFrom.startsWith('/admin')
            ? requestedFrom
            : '/admin';
      } else if (
        requestedFrom &&
        requestedFrom.startsWith('/app') &&
        (loggedInUser?.role === 'project_manager' || isValidEngineerRoute)
      ) {
        destination = requestedFrom;
      }
      navigate(destination, { replace: true });
    } catch (error) {
      setSubmitError(error.message || 'Sign in failed. Verify your email and password.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthLayout
      eyebrow="Workspace Access"
      title="Sign in to SiteSightAI"
      subtitle="Enter your project credentials to access schedules, site evidence, and delay assessments."
      footer={
        <div className="auth-footer-links">
          <span>Need a project account?</span>
          <Link to="/register" className="auth-inline-link">
            Create an account
          </Link>
        </div>
      }
    >
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <TextInput
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          placeholder="engineer@company.com"
          value={email}
          error={errors.email}
          onChange={(event) => {
            setEmail(event.target.value);
            clearFieldError('email');
          }}
        />

        <PasswordInput
          label="Password"
          name="password"
          autoComplete="current-password"
          placeholder="Enter your password"
          value={password}
          error={errors.password}
          onChange={(event) => {
            setPassword(event.target.value);
            clearFieldError('password');
          }}
        />

        <div className="auth-form__row">
          <label className="auth-checkbox">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(event) => setRememberMe(event.target.checked)}
            />
            <span>Remember me</span>
          </label>

          <Link to="/forgot-password" className="auth-inline-link">
            Forgot password?
          </Link>
        </div>

        <Button type="submit" variant="primary" className="auth-submit-btn" disabled={submitting}>
          {submitting ? 'Signing in...' : 'Log in'}
        </Button>

        {submitError && (
          <div className="auth-notice auth-notice--error" role="alert">
            <strong>Authentication failed</strong>
            <span>{submitError}</span>
          </div>
        )}

        {!submitError && sessionNotice && (
          <div className="auth-notice auth-notice--error" role="status">
            <strong>Session notice</strong>
            <span>{sessionNotice}</span>
          </div>
        )}
      </form>
    </AuthLayout>
  );
}
