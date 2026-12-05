'use client';

import React from 'react';

/**
 * Generic server-side paginated/sorted/searchable table. The caller owns the
 * actual data fetch (page/limit/search/sort are controlled props) — this
 * component only renders what it's given and emits intent callbacks.
 */
const DataTable = ({
  columns,
  rows,
  rowKey,
  loading,
  error,
  search,
  onSearchChange,
  searchPlaceholder = 'Search...',
  filters,
  sort,
  onSortChange,
  page,
  totalPages,
  total,
  onPageChange,
  onRowClick,
  emptyMessage = 'Nothing here yet.',
}) => {
  const sortDir = sort?.startsWith('-') ? -1 : 1;
  const sortField = sort ? sort.replace(/^-/, '') : null;

  const handleSort = (column) => {
    if (!column.sortable || !onSortChange) return;
    const isSameField = sortField === column.key;
    // Same column: flip direction. Different column: start descending.
    onSortChange(isSameField && sortDir === -1 ? column.key : `-${column.key}`);
  };

  return (
    <div>
      {(onSearchChange || filters) && (
        <div className="admin-filter-bar">
          {onSearchChange && (
            <input
              type="search"
              value={search || ''}
              onChange={(event) => onSearchChange(event.target.value)}
              placeholder={searchPlaceholder}
              aria-label={searchPlaceholder}
            />
          )}
          {filters}
        </div>
      )}

      {error && <div className="admin-error-banner">{error}</div>}

      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column.key} onClick={() => handleSort(column)} scope="col">
                  {column.label}
                  {column.sortable && sortField === column.key ? (sortDir === 1 ? ' ▲' : ' ▼') : ''}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              Array.from({ length: 5 }).map((_, index) => (
                <tr key={`skeleton-${index}`}>
                  <td colSpan={columns.length}>
                    <div className="admin-skeleton-row" />
                  </td>
                </tr>
              ))
            ) : rows.length === 0 ? (
              <tr>
                <td colSpan={columns.length}>
                  <div className="admin-empty-state">{emptyMessage}</div>
                </td>
              </tr>
            ) : (
              rows.map((row) => (
                <tr
                  key={rowKey(row)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  style={onRowClick ? { cursor: 'pointer' } : undefined}
                >
                  {columns.map((column) => <td key={column.key}>{column.render ? column.render(row) : row[column.key]}</td>)}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {onPageChange && (
        <div className="admin-pagination">
          <span>
            Page {page} of {totalPages} · {total} total
          </span>
          <div className="admin-pagination__buttons">
            <button type="button" onClick={() => onPageChange(1)} disabled={page <= 1}>
              « First
            </button>
            <button type="button" onClick={() => onPageChange(page - 1)} disabled={page <= 1}>
              ‹ Prev
            </button>
            <button type="button" onClick={() => onPageChange(page + 1)} disabled={page >= totalPages}>
              Next ›
            </button>
            <button type="button" onClick={() => onPageChange(totalPages)} disabled={page >= totalPages}>
              Last »
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default DataTable;
