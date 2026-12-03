'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import api from '../../../config/api';
import KpiCard from '../../../components/admin/KpiCard';

const pct = (value) => (value === null || value === undefined ? 'N/A' : `${value}%`);

const GRID = '#d9e8de';
const AXIS = '#63736d';
const TOOLTIP_STYLE = { background: '#ffffff', border: '1px solid #d9e8de', color: '#10231f', fontSize: 13 };
const ACCENT = '#02a95c';
const NEUTRAL = '#9fb0a7';
const WARNING = '#c98505';
const DANGER = '#d94d2f';

const AdminOverviewPage = () => {
  const [data, setData] = useState(null);
  const [failures, setFailures] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([api.get('/admin/overview'), api.get('/admin/ai-usage/failures', { params: { limit: 8 } })])
      .then(([overviewResponse, failuresResponse]) => {
        if (cancelled) return;
        setData(overviewResponse.data);
        setFailures(failuresResponse.data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.message || 'Unable to load the overview.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const histogramData = useMemo(() => {
    if (!data?.scoreHistogram) return [];
    return Object.entries(data.scoreHistogram).map(([bucket, count]) => ({ bucket, count }));
  }, [data]);

  const componentScoreData = useMemo(() => {
    if (!data?.averageScores) return [];
    const labels = { overall: 'Overall', content: 'Content', communication: 'Communication', confidence: 'Confidence' };
    return Object.entries(labels).map(([key, label]) => ({ label, score: data.averageScores[key] ?? 0 }));
  }, [data]);

  const evaluatorStatusData = useMemo(() => {
    if (!data?.evaluatorStatus) return [];
    return Object.entries(data.evaluatorStatus).map(([status, count]) => ({ status, count }));
  }, [data]);

  const llmByDay = useMemo(() => {
    if (!data?.llmUsageByDayAndPurpose) return [];
    const byDate = {};
    data.llmUsageByDayAndPurpose.forEach((row) => {
      byDate[row.date] = byDate[row.date] || { date: row.date };
      byDate[row.date][row.purpose] = (byDate[row.date][row.purpose] || 0) + row.calls;
    });
    return Object.values(byDate).sort((a, b) => (a.date > b.date ? 1 : -1));
  }, [data]);

  const llmPurposes = useMemo(() => [...new Set((data?.llmUsageByDayAndPurpose || []).map((row) => row.purpose))], [data]);

  if (loading) {
    return (
      <div className="admin-card">
        <div className="admin-skeleton-row" style={{ width: '40%' }} />
        <div className="admin-skeleton-row" />
        <div className="admin-skeleton-row" style={{ width: '70%' }} />
      </div>
    );
  }

  if (error) return <div className="admin-error-banner">{error}</div>;
  if (!data) return null;

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>Overview</h1>
          <p>Platform-wide statistics across all users and sessions.</p>
        </div>
      </div>

      <div className="admin-kpi-grid">
        <KpiCard label="Total users" value={data.totals.users} hint={`+${data.newUsers.today} today`} />
        <KpiCard label="Total sessions" value={data.totals.sessions} hint={`+${data.newSessions.today} today`} />
        <KpiCard label="Total questions" value={data.totals.questions} />
        <KpiCard label="Total answers" value={data.totals.answers} />
        <KpiCard label="Active users (7d)" value={data.activeUsers7d} />
        <KpiCard label="Avg overall score" value={pct(data.averageScores.overall)} />
        <KpiCard label="LLM calls (all time)" value={data.llmUsage.calls} hint={`${data.llmUsage.errors} errors`} />
        <KpiCard label="Avg LLM latency" value={data.llmUsage.avgLatencyMs !== null ? `${data.llmUsage.avgLatencyMs} ms` : 'N/A'} />
        <KpiCard
          label="Question fallback rate"
          value={data.questionJudge.fallbackRate !== null ? `${Math.round(data.questionJudge.fallbackRate * 100)}%` : 'N/A'}
          hint={`${data.questionJudge.totalQuestions} questions judged`}
        />
        <KpiCard
          label="Question regeneration rate"
          value={data.questionJudge.regenerationRate !== null ? `${Math.round(data.questionJudge.regenerationRate * 100)}%` : 'N/A'}
        />
      </div>

      <div className="admin-grid-2">
        <section className="admin-card">
          <h2>Sessions per day (30d)</h2>
          <div className="admin-chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.sessionsPerDay}>
                <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
                <XAxis dataKey="date" stroke={AXIS} fontSize={11} />
                <YAxis stroke={AXIS} fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Line type="monotone" dataKey="count" stroke={ACCENT} strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="admin-card">
          <h2>Overall score distribution</h2>
          <div className="admin-chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={histogramData}>
                <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
                <XAxis dataKey="bucket" stroke={AXIS} fontSize={11} />
                <YAxis stroke={AXIS} fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="count" fill={ACCENT} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="admin-card">
          <h2>Average component scores</h2>
          <div className="admin-chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={componentScoreData} layout="vertical">
                <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
                <XAxis type="number" domain={[0, 100]} stroke={AXIS} fontSize={11} />
                <YAxis type="category" dataKey="label" stroke={AXIS} fontSize={11} width={100} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="score" fill={ACCENT} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="admin-card">
          <h2>Evaluator status (all answers)</h2>
          <div className="admin-chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={evaluatorStatusData}>
                <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
                <XAxis dataKey="status" stroke={AXIS} fontSize={11} />
                <YAxis stroke={AXIS} fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="count" fill={NEUTRAL} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="admin-card">
          <h2>LLM calls per day by purpose (30d)</h2>
          <div className="admin-chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={llmByDay}>
                <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
                <XAxis dataKey="date" stroke={AXIS} fontSize={11} />
                <YAxis stroke={AXIS} fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                {llmPurposes.map((purpose, index) => (
                  <Bar key={purpose} dataKey={purpose} stackId="llm" fill={[ACCENT, NEUTRAL, '#c7d6cd', WARNING][index % 4]} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="admin-card">
          <h2>Recent LLM failures</h2>
          {failures.length === 0 ? (
            <div className="admin-empty-state">No recent failures.</div>
          ) : (
            <table className="admin-kv-table">
              <tbody>
                {failures.map((failure) => (
                  <tr key={failure.id}>
                    <td>{failure.purpose}</td>
                    <td>
                      {failure.model} — {failure.error}
                      <br />
                      <span style={{ color: 'var(--a-muted)' }}>{failure.createdAt}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </div>
  );
};

export default AdminOverviewPage;
