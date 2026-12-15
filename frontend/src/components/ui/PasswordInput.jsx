import { useId, useState } from 'react';
import { EyeIcon, EyeOffIcon } from './Icons';
import './ui.css';

export function PasswordInput({
  label,
  hint,
  error,
  id,
  className = '',
  ...props
}) {
  const [visible, setVisible] = useState(false);
  const generatedId = useId();
  const inputId = id || generatedId;

  return (
    <div className={`ui-field ${className}`}>
      {label && (
        <label htmlFor={inputId} className="ui-field__label">
          {label}
        </label>
      )}
      <div className="ui-password-wrap">
        <input
          id={inputId}
          type={visible ? 'text' : 'password'}
          className={`ui-input ui-input--password ${error ? 'ui-input--error' : ''}`}
          {...props}
        />
        <button
          type="button"
          className="ui-password-toggle"
          onClick={() => setVisible((prev) => !prev)}
          aria-label={visible ? 'Hide password' : 'Show password'}
          aria-pressed={visible}
        >
          {visible ? <EyeOffIcon size={15} /> : <EyeIcon size={15} />}
        </button>
      </div>
      {error ? (
        <span className="ui-field__error">{error}</span>
      ) : (
        hint && <span className="ui-field__hint">{hint}</span>
      )}
    </div>
  );
}
