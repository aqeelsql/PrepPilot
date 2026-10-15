'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import api from '../config/api';
import SkeletonLoader from '../components/SkeletonLoader';

const StatCard = ({ label, value, change }) => {
  const positive = Number(change) >= 0;
  return (
    <article className="stat-card">
      <span>{label}</span>
      <strong>{value}</strong>
      {/* change is null when either week has no real score to compare */}
      {change !== null && change !== undefined && (
        <em className={positive ? 'badge badge--success' : 'badge badge--danger'}>
          {positive ? 'Up' : 'Down'} {Math.abs(change)}
        </em>
      )}
    </article>
  );
};

const percentOrNA = (value) => (value === null || value === undefined ? 'Not available' : `${value}%`);

const Dashboard = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();

  useEffect(() => {
    const loadStats = async () => {
      try {
        const response = await api.get('/dashboard/stats');
        setData(response.data);
      } catch (error) {
        console.error(error);
      } finally {
        setLoading(false);
      }
    };

    loadStats();
  }, []);

  if (loading) return <SkeletonLoader rows={5} />;

  const stats = data?.stats || {};
  const weeklyChanges = stats.weeklyChanges || {};
  const userName = data?.user?.name || JSON.parse(localStorage.getItem('user') || '{}')?.name || 'there';

  return (
    <div className="screen-stack">
      <section className="hero-panel">
        <div>
          <p className="eyebrow">Dashboard</p>
          <h2>Welcome back, {userName.split(' ')[0]}</h2>
          <p>Ready for today's practice?</p>
        </div>
        <button className="gradient-button" onClick={() => router.push('/interview/setup')}>
          Start New Interview
        </button>
      </section>

      <section className="stats-grid">
        <StatCard label="Avg Confidence (estimate)" value={percentOrNA(stats.avgConfidence)} change={weeklyChanges.confidence} />
        <StatCard label="Total Interviews" value={stats.totalInterviews || 0} change={weeklyChanges.interviews} />
        <StatCard label="Communication Score (estimate)" value={percentOrNA(stats.communicationScore)} change={weeklyChanges.communication} />
        <StatCard label="Content (AI estimate)" value={percentOrNA(stats.answerQuality)} change={weeklyChanges.answerQuality} />
      </section>

      <section className="dashboard-columns">
        <article className="panel panel--wide">
          <div className="panel-header">
            <h3>Confidence Trend (estimate)</h3>
            <span>Last 7 sessions</span>
          </div>
          <div className="chart-box">
            <ResponsiveContainer width="100%" height={290}>
              <LineChart data={data?.confidenceTrend || []}>
                <CartesianGrid stroke="#dce8e1" strokeDasharray="3 3" />
                <XAxis dataKey="date" stroke="#63736d" />
                <YAxis stroke="#63736d" domain={[0, 100]} />
                <Tooltip contentStyle={{ background: '#ffffff', border: '1px solid #d9e8de', color: '#10231f' }} />
                <Line
                  type="monotone"
                  dataKey="score"
                  stroke="#02a95c"
                  strokeWidth={3}
                  dot={{ r: 5, fill: '#02a95c' }}
                  connectNulls
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </article>

        <article className="panel weak-areas-panel">
          <div className="panel-header">
            <h3>Areas to Improve</h3>
          </div>
          <div className="weak-list">
            {(data?.weakAreas || []).map((area, index) => (
              <div className="weak-item" key={`${area.area}-${index}`}>
                <span className={`badge ${area.severity === 'critical' ? 'badge--danger' : 'badge--warning'}`}>
                  {area.severity}
                </span>
                <strong>{area.area}</strong>
                <p>{area.description}</p>
              </div>
            ))}
          </div>
        </article>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>Recent Interviews</h3>
          <Link href="/history">View all</Link>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Job Role</th>
                <th>Mode</th>
                <th>Duration</th>
                <th>Score</th>
                <th>Report</th>
              </tr>
            </thead>
            <tbody>
              {(data?.recentInterviews || []).map((item) => (
                <tr key={item._id}>
                  <td>{new Date(item.createdAt).toLocaleDateString()}</td>
                  <td>{item.jobRole}</td>
                  <td><span className={`mode-badge mode-badge--${item.mode}`}>{item.mode}</span></td>
                  <td>{Math.round((item.duration || 0) / 60)} min</td>
                  <td>{percentOrNA(item.overallScore)}</td>
                  <td><Link href={`/interview/${item._id}/report`}>View Report</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};

export default Dashboard;
