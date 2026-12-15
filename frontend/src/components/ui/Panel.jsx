import './ui.css';

export function Panel({ children, className = '' }) {
  return <section className={`panel ui-panel ${className}`}>{children}</section>;
}

export function PanelHeader({ title, subtitle, actions, className = '' }) {
  return (
    <div className={`ui-panel__header ${className}`}>
      <div className="ui-panel__heading">
        {title && <h2 className="ui-panel__title">{title}</h2>}
        {subtitle && <p className="ui-panel__subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="ui-panel__actions">{actions}</div>}
    </div>
  );
}

export function PanelBody({ children, className = '', padded = true }) {
  return (
    <div className={`ui-panel__body ${padded ? 'ui-panel__body--padded' : ''} ${className}`}>
      {children}
    </div>
  );
}
