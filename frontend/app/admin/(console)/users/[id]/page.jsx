'use client';

import React, { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import api from '../../../../../config/api';

const pct = (value) => (value === null || value === undefined ? 'N/A' : `${value}%`);

const AdminUserDetailPage = () => {
  const { id } = useParams();
  const router = useRouter();
  const [user, setUser] = useState(null);
  const [error, setError] = useState('');

  const load = () => {
    api
      .get(`/admin/users/${id}`)
      .then((response) => setUser(response.data))
      .catch((err) => setError(err.response?.data?.message || 'Unable to load this user.'));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  if (error) return <div className="admin-error-banner">{error}</div>;
  if (!user) return <div className="admin-skeleton-row" />;

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>{user.fullName}</h1>
          <p>{user.email}</p>
        </div>
        <button type="button" className="admin-button admin-button--ghost" onClick={() => router.push(`/admin/sessions?userId=${id}`)}>
          View sessions
        </button>
      </div>

      <section className="admin-card">
        <h2>Profile</h2>
        <table className="admin-kv-table">
          <tbody>
            <tr><td>Role</td><td>{user.role}</td></tr>
            <tr><td>Status</td><td>{user.isActive ? 'Active' : 'Disabled'}</td></tr>
            <tr><td>Target job role</td><td>{user.targetJobRole || '—'}</td></tr>
            <tr><td>Joined</td><td>{user.createdAt ? new Date(user.createdAt).toLocaleString() : '—'}</td></tr>
            <tr><td>Last login</td><td>{user.lastLogin ? new Date(user.lastLogin).toLocaleString() : '—'}</td></tr>
            <tr><td>Last activity</td><td>{user.lastActivity ? new Date(user.lastActivity).toLocaleString() : '—'}</td></tr>
            <tr><td>Session count</td><td>{user.sessionCount}</td></tr>
          </tbody>
        </table>
      </section>

      <section className="admin-card">
        <h2>Average scores</h2>
        <div className="admin-kpi-grid">
          <div className="admin-kpi-card"><span>Overall</span><strong>{pct(user.averageScores.overall)}</strong></div>
          <div className="admin-kpi-card"><span>Content</span><strong>{pct(user.averageScores.content)}</strong></div>
          <div className="admin-kpi-card"><span>Communication</span><strong>{pct(user.averageScores.communication)}</strong></div>
          <div className="admin-kpi-card"><span>Confidence</span><strong>{pct(user.averageScores.confidence)}</strong></div>
        </div>
      </section>
    </div>
  );
};

export default AdminUserDetailPage;
