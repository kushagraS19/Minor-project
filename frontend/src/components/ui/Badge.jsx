import './ui.css';

export function Badge({ children, tone = 'neutral', className = '' }) {
  const classes = ['status-badge', `status-badge--${tone}`, className]
    .filter(Boolean)
    .join(' ');
  return <span className={classes}>{children}</span>;
}
