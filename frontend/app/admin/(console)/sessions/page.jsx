'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import api from '../../../../config/api';
import DataTable from '../../../../components/admin/DataTable';

const pct = (value) => (value === null || value === undefined ? 'N/A' : `${value}%`);

const AdminSessionsPage = () => {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [result, setResult] = useState({ items: [], total: 0, page: 1, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);
  const [userId, setUserId] = useState(searchParams.get('userId') || '');
  const [mode, setMode] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [minScore, setMinScore] = useState('');
  const [maxScore, setMaxScore] = useState('');
  const [evaluatorStatus, setEvaluatorStatus] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    api
      .get('/admin/sessions', {
        params: {
          page,
          limit: 20,
          userId,
          mode,
          dateFrom,
          dateTo,
          minScore: minScore || undefined,
          maxScore: maxScore || undefined,
          evaluatorStatus,
        },
      })
      .then((response) => {
        setResult(response.data);
        setError('');
      })
      .catch((err) => setError(err.response?.data?.message || 'Unable to load sessions.'))
      .finally(() => setLoading(false));
  }, [page, userId, mode, dateFrom, dateTo, minScore, maxScore, evaluatorStatus]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setPage(1);
  }, [userId, mode, dateFrom, dateTo, minScore, maxScore, evaluatorStatus]);

  const exportCsv = async () => {
    // The export route requires the same Bearer auth as every other admin
    // endpoint, which a plain window.open() link can't send — fetch it
    // through the authenticated axios instance and save the response as a
    // file instead of linking directly to the URL.
    try {
      const response = await api.get('/admin/sessions/export.csv', {
        params: { userId, mode, dateFrom, dateTo },
        responseType: 'blob',
      });
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'text/csv' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'sessions.csv';
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.response?.data?.message || 'Unable to export sessions.');
    }
  };

  const columns = [
    { key: 'jobRole', label: 'Job Role' },
    { key: 'mode', label: 'Mode', render: (row) => <span className="admin-badge admin-badge--muted">{row.mode}</span> },
    { key: 'status', label: 'Status' },
    { key: 'createdAt', label: 'Date', sortable: true, render: (row) => (row.createdAt ? new Date(row.createdAt).toLocaleDateString() : '—') },
    { key: 'overallScore', label: 'Overall', render: (row) => pct(row.overallScore) },
    { key: 'confidenceScore', label: 'Confidence', render: (row) => pct(row.confidenceScore) },
  ];

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>Sessions</h1>
          <p>{result.total} total sessions.</p>
        </div>
        <button type="button" className="admin-button admin-button--ghost" onClick={exportCsv}>
          Export CSV
        </button>
      </div>

      <DataTable
        columns={columns}
        rows={result.items}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        filters={
          <>
            <input placeholder="User ID" value={userId} onChange={(e) => setUserId(e.target.value)} />
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="">All modes</option>
              <option value="tutor">Tutor</option>
              <option value="mock">Mock</option>
            </select>
            <select value={evaluatorStatus} onChange={(e) => setEvaluatorStatus(e.target.value)}>
              <option value="">Any evaluator status</option>
              <option value="ok">ok</option>
              <option value="pending">pending</option>
              <option value="failed">failed</option>
              <option value="skipped">skipped</option>
            </select>
            <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
            <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
            <input type="number" placeholder="Min score" value={minScore} onChange={(e) => setMinScore(e.target.value)} style={{ width: 100 }} />
            <input type="number" placeholder="Max score" value={maxScore} onChange={(e) => setMaxScore(e.target.value)} style={{ width: 100 }} />
          </>
        }
        page={result.page}
        totalPages={result.totalPages}
        total={result.total}
        onPageChange={setPage}
        onRowClick={(row) => router.push(`/admin/sessions/${row.id}`)}
        emptyMessage="No sessions match these filters."
      />
    </div>
  );
};

export default AdminSessionsPage;
