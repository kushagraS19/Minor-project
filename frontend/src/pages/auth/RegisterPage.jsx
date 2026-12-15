import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { AuthLayout } from '../../components/auth/AuthLayout';
import { Button } from '../../components/ui/Button';
import { TextInput } from '../../components/ui/Input';
import { PasswordInput } from '../../components/ui/PasswordInput';
import { useAuthSession } from '../../hooks/useAuthSession';
import { getDefaultRouteForRole, loginUser, registerUser } from '../../services/apiClient';
import {
  validateConfirmPassword,
  validateEmail,
  validateFullName,
  validatePassword,
} from '../../utils/authValidation';
import './AuthPages.css';

const ROLE_OPTIONS = [
  {
    value: 'project_manager',
    title: 'Project Manager',
    desc: 'Create projects, manage schedules, confirm progress, and review delays.',
  },
  {
    value: 'site_engineer',
    title: 'Site Engineer',
    desc: 'View assigned projects and upload GPS-tagged site evidence.',
  },
];

export function RegisterPage() {
  const navigate = useNavigate();
  const { user, isAuthenticated, loadingUser } = useAuthSession();
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('project_manager');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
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
    setErrors((prev) => {
      if (!prev[field]) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
  }

  function deriveUsername(rawName, rawEmail) {
    const cleanName = rawName
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9_.-]+/g, '_')
      .replace(/^_+|_+$/g, '');
    if (cleanName.length >= 3) return cleanName.slice(0, 100);
    const local = (rawEmail.split('@')[0] || 'user')
      .toLowerCase()
      .replace(/[^a-z0-9_.-]+/g, '_');
    return local.length >= 3 ? local.slice(0, 100) : `user_${local}`;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const nextErrors = {};
    const nameError = validateFullName(fullName);
    const emailError = validateEmail(email);
    const passwordError = validatePassword(password, { requireMinLength: true });
    const confirmError = validateConfirmPassword(password, confirmPassword);

    if (nameError) nextErrors.fullName = nameError;
    if (emailError) nextErrors.email = emailError;
    if (!role) nextErrors.role = 'Select a project role.';
    if (passwordError) nextErrors.password = passwordError;
    if (confirmError) nextErrors.confirmPassword = confirmError;

    setErrors(nextErrors);
    setSubmitError('');
    if (Object.keys(nextErrors).length > 0) {
      return;
    }

    setSubmitting(true);
    try {
      const normalizedEmail = email.trim().toLowerCase();
      await registerUser({
        username: deriveUsername(fullName, normalizedEmail),
        email: normalizedEmail,
        password,
        role,
      });
      await loginUser({
        email: normalizedEmail,
        password,
        rememberMe: true,
      });
      navigate(getDefaultRouteForRole(role), { replace: true });
    } catch (error) {
      setSubmitError(error.message || 'Account registration failed. Please check your details.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthLayout
      eyebrow="Account Setup"
      title="Create a SiteSightAI account"
      subtitle="Select your operational role and register your workspace profile."
      footer={
        <div className="auth-footer-links">
          <span>Already have an account?</span>
          <Link to="/login" className="auth-inline-link">
            Sign in
          </Link>
        </div>
      }
    >
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <TextInput
          label="Full name"
          type="text"
          name="fullName"
          autoComplete="name"
          placeholder="e.g. Aarav Deshmukh"
          value={fullName}
          error={errors.fullName}
          onChange={(event) => {
            setFullName(event.target.value);
            clearFieldError('fullName');
          }}
        />

        <TextInput
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          placeholder="name@company.com"
          value={email}
          error={errors.email}
          onChange={(event) => {
            setEmail(event.target.value);
            clearFieldError('email');
          }}
        />

        <div className="role-picker">
          <span className="ui-field__label">Role</span>
          <div className="role-picker__grid" role="radiogroup" aria-label="User role">
            {ROLE_OPTIONS.map((option) => {
              const selected = role === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  className={`role-option ${selected ? 'role-option--selected' : ''}`}
                  onClick={() => {
                    setRole(option.value);
                    clearFieldError('role');
                  }}
                >
                  <span className="role-option__title">{option.title}</span>
                  <span className="role-option__desc">{option.desc}</span>
                </button>
              );
            })}
          </div>
          {errors.role && <span className="ui-field__error">{errors.role}</span>}
        </div>

        <PasswordInput
          label="Password"
          name="password"
          autoComplete="new-password"
          placeholder="Minimum 8 characters"
          hint="Use at least 8 characters."
          value={password}
          error={errors.password}
          onChange={(event) => {
            setPassword(event.target.value);
            clearFieldError('password');
          }}
        />

        <PasswordInput
          label="Confirm password"
          name="confirmPassword"
          autoComplete="new-password"
          placeholder="Re-enter your password"
          value={confirmPassword}
          error={errors.confirmPassword}
          onChange={(event) => {
            setConfirmPassword(event.target.value);
            clearFieldError('confirmPassword');
          }}
        />

        <Button type="submit" variant="primary" className="auth-submit-btn" disabled={submitting}>
          {submitting ? 'Creating account...' : 'Create account'}
        </Button>

        {submitError && (
          <div className="auth-notice auth-notice--error" role="alert">
            <strong>Registration failed</strong>
            <span>{submitError}</span>
          </div>
        )}
      </form>
    </AuthLayout>
  );
}
