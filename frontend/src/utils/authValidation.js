const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateEmail(email) {
  const cleaned = (email || '').trim();
  if (!cleaned) {
    return 'Email address is required.';
  }
  if (!EMAIL_PATTERN.test(cleaned)) {
    return 'Enter a valid email address.';
  }
  return '';
}

export function validateFullName(name) {
  const cleaned = (name || '').trim();
  if (!cleaned) {
    return 'Full name is required.';
  }
  if (cleaned.length < 2) {
    return 'Full name must be at least 2 characters.';
  }
  return '';
}

export function validatePassword(password, { requireMinLength = true } = {}) {
  if (!password) {
    return 'Password is required.';
  }
  if (requireMinLength && password.length < 8) {
    return 'Password must be at least 8 characters.';
  }
  return '';
}

export function validateConfirmPassword(password, confirmPassword) {
  if (!confirmPassword) {
    return 'Please confirm your password.';
  }
  if (password !== confirmPassword) {
    return 'Passwords do not match.';
  }
  return '';
}
