import './ui.css';

export function DataTable({
  columns,
  rows = [],
  rowKey = 'id',
  emptyTitle = 'No records yet',
  emptyDescription = 'Connect this workspace to the SiteSightAI API to load records.',
  emptyAction,
  onRowClick,
}) {
  if (!rows || rows.length === 0) {
    return (
      <div className="ui-table-empty">
        <div className="ui-table-empty__title">{emptyTitle}</div>
        <p className="ui-table-empty__desc">{emptyDescription}</p>
        {emptyAction && <div className="ui-table-empty__action">{emptyAction}</div>}
      </div>
    );
  }

  return (
    <div className="ui-table-wrap">
      <table className="ui-table">
        <thead>
          <tr>
            {columns.map((col) => (
              <th key={col.key} className={col.align === 'right' ? 'ui-table__num' : ''}>
                {col.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row[rowKey]}
              className={onRowClick ? 'ui-table__row--interactive' : ''}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
            >
              {columns.map((col) => (
                <td key={col.key} className={col.align === 'right' ? 'ui-table__num' : ''}>
                  {col.render ? col.render(row) : row[col.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
