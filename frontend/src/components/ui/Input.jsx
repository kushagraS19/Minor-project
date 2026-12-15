import { useId } from 'react';
import './ui.css';

export function TextInput({ label, hint, error, id, className = '', ...props }) {
  const generatedId = useId();
  const inputId = id || generatedId;

  return (
    <div className={`ui-field ${className}`}>
      {label && (
        <label htmlFor={inputId} className="ui-field__label">
          {label}
        </label>
      )}
      <input
        id={inputId}
        className={`ui-input ${error ? 'ui-input--error' : ''}`}
        {...props}
      />
      {error ? (
        <span className="ui-field__error">{error}</span>
      ) : (
        hint && <span className="ui-field__hint">{hint}</span>
      )}
    </div>
  );
}

export function SelectInput({ label, hint, error, id, children, className = '', ...props }) {
  const generatedId = useId();
  const selectId = id || generatedId;

  return (
    <div className={`ui-field ${className}`}>
      {label && (
        <label htmlFor={selectId} className="ui-field__label">
          {label}
        </label>
      )}
      <select
        id={selectId}
        className={`ui-input ui-select ${error ? 'ui-input--error' : ''}`}
        {...props}
      >
        {children}
      </select>
      {error ? (
        <span className="ui-field__error">{error}</span>
      ) : (
        hint && <span className="ui-field__hint">{hint}</span>
      )}
    </div>
  );
}

export function TextArea({ label, hint, error, id, rows = 3, className = '', ...props }) {
  const generatedId = useId();
  const areaId = id || generatedId;

  return (
    <div className={`ui-field ${className}`}>
      {label && (
        <label htmlFor={areaId} className="ui-field__label">
          {label}
        </label>
      )}
      <textarea
        id={areaId}
        rows={rows}
        className={`ui-input ui-textarea ${error ? 'ui-input--error' : ''}`}
        {...props}
      />
      {error ? (
        <span className="ui-field__error">{error}</span>
      ) : (
        hint && <span className="ui-field__hint">{hint}</span>
      )}
    </div>
  );
}
