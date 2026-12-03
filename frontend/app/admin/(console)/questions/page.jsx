'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import api from '../../../../config/api';
import DataTable from '../../../../components/admin/DataTable';

const AdminQuestionsPage = () => {
  const router = useRouter();
  const [result, setResult] = useState({ items: [], total: 0, page: 1, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    api
      .get('/admin/questions', { params: { page, limit: 20, search } })
      .then((response) => {
        setResult(response.data);
        setError('');
      })
      .catch((err) => setError(err.response?.data?.message || 'Unable to load questions.'))
      .finally(() => setLoading(false));
  }, [page, search]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setPage(1);
  }, [search]);

  const columns = [
    { key: 'questionText', label: 'Question' },
    { key: 'order', label: 'Order' },
    {
      key: 'flagged',
      label: 'Flags',
      render: (row) => (
        <>
          {row.flagged && <span className="admin-badge admin-badge--warning">Flagged</span>}{' '}
          {row.disabled && <span className="admin-badge admin-badge--danger">Disabled</span>}
        </>
      ),
    },
    { key: 'createdAt', label: 'Created', render: (row) => (row.createdAt ? new Date(row.createdAt).toLocaleDateString() : '—') },
  ];

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>Questions</h1>
          <p>{result.total} total questions.</p>
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={result.items}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search question text"
        page={result.page}
        totalPages={result.totalPages}
        total={result.total}
        onPageChange={setPage}
        onRowClick={(row) => router.push(`/admin/questions/${row.id}`)}
        emptyMessage="No questions match this search."
      />
    </div>
  );
};

export default AdminQuestionsPage;
