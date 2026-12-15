import { useState } from 'react';
import { Link } from 'react-router-dom';
import { AuthLayout } from '../../components/auth/AuthLayout';
import { Button } from '../../components/ui/Button';
import { TextInput } from '../../components/ui/Input';
import { PasswordInput } from '../../components/ui/PasswordInput';
import { validateEmail, validatePassword } from '../../utils/authValidation';
import './AuthPages.css';

export function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(false);
  const [errors, setErrors] = useState({});
  const [validatedPreview, setValidatedPreview] = useState(false);

  function clearFieldError(field) {
    setValidatedPreview(false);
    setErrors((prev) => {
      if (!prev[field]) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
  }

  function handleSubmit(event) {
    event.preventDefault();
    const nextErrors = {};
    const emailError = validateEmail(email);
    const passwordError = validatePassword(password, { requireMinLength: false });

    if (emailError) nextErrors.email = emailError;
    if (passwordError) nextErrors.password = passwordError;

    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      setValidatedPreview(false);
      return;
    }

    setValidatedPreview(true);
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

        <Button type="submit" variant="primary" className="auth-submit-btn">
          Log in
        </Button>

        {validatedPreview && (
          <div className="auth-notice" role="status">
            <strong>Form inputs validated (UI Preview)</strong>
            <span>
              Backend login is not connected yet. Inputs for{' '}
              <span className="mono">{email.trim()}</span>
              {rememberMe ? ' (remember session selected)' : ''} passed validation.
            </span>
          </div>
        )}
      </form>
    </AuthLayout>
  );
}
