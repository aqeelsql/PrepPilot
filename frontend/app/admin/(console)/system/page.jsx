'use client';

import React, { useEffect, useState } from 'react';
import api from '../../../../config/api';

const StatusBadge = ({ ok }) => <span className={`admin-status-dot admin-status-dot--${ok ? 'ok' : 'down'}`}>{ok ? 'Operational' : 'Down'}</span>;

const AdminSystemPage = () => {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .get('/admin/system')
      .then((response) => setStatus(response.data))
      .catch((err) => setError(err.response?.data?.message || 'Unable to load system status.'));
  }, []);

  if (error) return <div className="admin-error-banner">{error}</div>;
  if (!status) return <div className="admin-skeleton-row" />;

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>System</h1>
          <p>Configured status only — this never makes a live call to any external service, so it stays fast and free.</p>
        </div>
      </div>

      <div className="admin-kpi-grid">
        <div className="admin-kpi-card">
          <span>Database</span>
          <strong><StatusBadge ok={status.database.status === 'ok'} /></strong>
          {status.database.status !== 'ok' && <em>{status.database.status}</em>}
        </div>
        <div className="admin-kpi-card">
          <span>LLM (question generation / evaluation)</span>
          <strong><StatusBadge ok={status.llm.configured} /></strong>
          <em>{status.llm.model || 'No model configured'}{status.llm.fallbackModel ? ` (fallback: ${status.llm.fallbackModel})` : ''}</em>
        </div>
        <div className="admin-kpi-card">
          <span>Speech-to-text</span>
          <strong><StatusBadge ok={status.speechToText.configured} /></strong>
        </div>
        <div className="admin-kpi-card">
          <span>Text-to-speech</span>
          <strong><StatusBadge ok={status.textToSpeech.configured} /></strong>
        </div>
      </div>
    </div>
  );
};

export default AdminSystemPage;
