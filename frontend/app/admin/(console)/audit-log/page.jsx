'use client';

import React, { useCallback, useEffect, useState } from 'react';
import api from '../../../../config/api';
import DataTable from '../../../../components/admin/DataTable';

const AdminAuditLogPage = () => {
  const [result, setResult] = useState({ items: [], total: 0, page: 1, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);
  const [action, setAction] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    api
      .get('/admin/audit-logs', { params: { page, limit: 20, action } })
      .then((response) => {
        setResult(response.data);
        setError('');
      })
      .catch((err) => setError(err.response?.data?.message || 'Unable to load the audit log.'))
      .finally(() => setLoading(false));
  }, [page, action]);

  useEffect(() => {
    load();
  }, [load]);

  const columns = [
    { key: 'createdAt', label: 'When', render: (row) => (row.createdAt ? new Date(row.createdAt).toLocaleString() : '—') },
    { key: 'adminEmail', label: 'Admin' },
    { key: 'action', label: 'Action' },
    { key: 'targetType', label: 'Target type' },
    { key: 'targetId', label: 'Target ID' },
    { key: 'ip', label: 'IP' },
    { key: 'details', label: 'Details', render: (row) => <code style={{ fontSize: 12 }}>{JSON.stringify(row.details)}</code> },
  ];

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>Audit Log</h1>
          <p>Every mutating admin action — cannot be edited or deleted from this screen.</p>
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={result.items}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        filters={
          <select value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">All actions</option>
            <option value="user.update">user.update</option>
            <option value="user.delete_soft">user.delete_soft</option>
            <option value="user.delete_hard">user.delete_hard</option>
            <option value="question.update">question.update</option>
          </select>
        }
        page={result.page}
        totalPages={result.totalPages}
        total={result.total}
        onPageChange={setPage}
        emptyMessage="No audit entries match this filter."
      />
    </div>
  );
};

export default AdminAuditLogPage;
