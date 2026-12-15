import { useState } from 'react';
import { Link } from 'react-router-dom';
import { AuthLayout } from '../../components/auth/AuthLayout';
import { Button } from '../../components/ui/Button';
import { CheckShieldIcon } from '../../components/ui/Icons';
import { TextInput } from '../../components/ui/Input';
import { validateEmail } from '../../utils/authValidation';
import './AuthPages.css';

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [submittedEmail, setSubmittedEmail] = useState('');

  function handleSubmit(event) {
    event.preventDefault();
    const emailError = validateEmail(email);
    if (emailError) {
      setError(emailError);
      return;
    }
    setError('');
    setSubmittedEmail(email.trim());
  }

  return (
    <AuthLayout
      eyebrow="Account Recovery"
      title="Reset your password"
      subtitle="Enter your registered email address to request password reset instructions."
      footer={
        <div className="auth-footer-links">
          <span>Remembered your credentials?</span>
          <Link to="/login" className="auth-inline-link">
            Back to log in
          </Link>
        </div>
      }
    >
      {submittedEmail ? (
        <div className="auth-confirmation" role="status">
          <div className="auth-confirmation__box">
            <div className="auth-confirmation__head">
              <CheckShieldIcon size={16} />
              <span>Reset request preview recorded</span>
            </div>
            <p>
              If password recovery were connected to a backend mail service, reset
              instructions would be sent to <span className="mono">{submittedEmail}</span>.
            </p>
          </div>

          <p className="auth-confirmation__note">
            No email was dispatched because backend API integration is not enabled in this
            frontend UI phase.
          </p>

          <div className="auth-form__row">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => {
                setSubmittedEmail('');
                setEmail('');
              }}
            >
              Use a different email
            </Button>
            <Link to="/login" className="btn btn-primary ui-btn--sm">
              Return to log in
            </Link>
          </div>
        </div>
      ) : (
        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          <TextInput
            label="Email"
            type="email"
            name="email"
            autoComplete="email"
            placeholder="name@company.com"
            value={email}
            error={error}
            onChange={(event) => {
              setEmail(event.target.value);
              if (error) setError('');
            }}
          />

          <Button type="submit" variant="primary" className="auth-submit-btn">
            Send reset instructions
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
