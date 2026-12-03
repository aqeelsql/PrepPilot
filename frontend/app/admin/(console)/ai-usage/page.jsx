'use client';

import React, { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import api from '../../../../config/api';
import KpiCard from '../../../../components/admin/KpiCard';

const GRID = '#d9e8de';
const AXIS = '#63736d';
const TOOLTIP_STYLE = { background: '#ffffff', border: '1px solid #d9e8de', color: '#10231f', fontSize: 13 };
const ACCENT = '#02a95c';
const DANGER = '#d94d2f';

const AdminAiUsagePage = () => {
  const [usage, setUsage] = useState(null);
  const [failures, setFailures] = useState([]);
  const [error, setError] = useState('');
  const [days, setDays] = useState(30);

  useEffect(() => {
    Promise.all([api.get('/admin/ai-usage', { params: { days } }), api.get('/admin/ai-usage/failures', { params: { limit: 20 } })])
      .then(([usageResponse, failuresResponse]) => {
        setUsage(usageResponse.data);
        setFailures(failuresResponse.data);
        setError('');
      })
      .catch((err) => setError(err.response?.data?.message || 'Unable to load AI usage.'));
  }, [days]);

  if (error) return <div className="admin-error-banner">{error}</div>;
  if (!usage) return <div className="admin-skeleton-row" />;

  const chartData = usage.byDay.reduce((acc, row) => {
    const existing = acc.find((entry) => entry.date === row.date);
    if (existing) {
      existing.calls += row.calls;
      existing.errors += row.errors;
    } else {
      acc.push({ date: row.date, calls: row.calls, errors: row.errors });
    }
    return acc;
  }, []);

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>AI Usage</h1>
          <p>Groq (LLM) call volume, tokens, latency and errors, by day.</p>
        </div>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>

      <div className="admin-kpi-grid">
        <KpiCard label="Calls" value={usage.totals.calls} />
        <KpiCard label="Tokens" value={usage.totals.tokens} />
        <KpiCard label="Errors" value={usage.totals.errors} />
        <KpiCard label="Avg latency" value={usage.totals.avgLatencyMs !== null ? `${usage.totals.avgLatencyMs} ms` : 'N/A'} />
      </div>

      <section className="admin-card">
        <h2>Calls &amp; errors per day</h2>
        <div className="admin-chart-box">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
              <XAxis dataKey="date" stroke={AXIS} fontSize={11} />
              <YAxis stroke={AXIS} fontSize={11} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="calls" fill={ACCENT} radius={[4, 4, 0, 0]} />
              <Bar dataKey="errors" fill={DANGER} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="admin-card">
        <h2>By purpose and model</h2>
        <table className="admin-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Purpose</th>
              <th>Model</th>
              <th>Calls</th>
              <th>Errors</th>
              <th>Tokens</th>
              <th>Avg latency</th>
            </tr>
          </thead>
          <tbody>
            {usage.byDay.map((row, index) => (
              <tr key={index}>
                <td>{row.date}</td>
                <td>{row.purpose}</td>
                <td>{row.model}</td>
                <td>{row.calls}</td>
                <td>{row.errors}</td>
                <td>{row.tokens}</td>
                <td>{row.avgLatencyMs !== null ? `${row.avgLatencyMs} ms` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="admin-card">
        <h2>Recent failures</h2>
        {failures.length === 0 ? (
          <div className="admin-empty-state">No recent failures.</div>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>When</th>
                <th>Purpose</th>
                <th>Model</th>
                <th>Error</th>
              </tr>
            </thead>
            <tbody>
              {failures.map((failure) => (
                <tr key={failure.id}>
                  <td>{failure.createdAt ? new Date(failure.createdAt).toLocaleString() : '—'}</td>
                  <td>{failure.purpose}</td>
                  <td>{failure.model}</td>
                  <td>{failure.error}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
};

export default AdminAiUsagePage;
