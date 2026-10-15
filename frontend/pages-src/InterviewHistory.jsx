'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import api from '../config/api';
import SkeletonLoader from '../components/SkeletonLoader';

const InterviewHistory = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [filters, setFilters] = useState({ search: '', mode: '', role: '', page: 1 });
  const router = useRouter();

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        const response = await api.get('/interviews', { params: { ...filters, limit: 10 } });
        setData(response.data);
      } catch (error) {
        console.error(error);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [filters]);

  if (loading && !data) return <SkeletonLoader rows={4} />;

  const roles = [...new Set((data?.interviews || []).map((item) => item.jobRole))];

  return (
    <div className="screen-stack">
      <section className="stats-grid">
        {[
          ['Total Sessions', data?.summary?.totalSessions || 0],
          ['Avg Score (estimate)', data?.summary?.avgScore == null ? 'Not available' : `${data.summary.avgScore}%`],
          ['Tutor Sessions', data?.summary?.tutorSessions || 0],
          ['Mock Sessions', data?.summary?.mockSessions || 0],
        ].map(([label, value]) => (
          <article className="stat-card" key={label}><span>{label}</span><strong>{value}</strong></article>
        ))}
      </section>

      <section className="panel">
        <div className="filter-row">
          <input
            placeholder="Search by job role..."
            value={filters.search}
            onChange={(event) => setFilters({ ...filters, search: event.target.value, page: 1 })}
          />
          <select value={filters.mode} onChange={(event) => setFilters({ ...filters, mode: event.target.value, page: 1 })}>
            <option value="">All Modes</option>
            <option value="tutor">Tutor</option>
            <option value="mock">Mock</option>
          </select>
          <select value={filters.role} onChange={(event) => setFilters({ ...filters, role: event.target.value, page: 1 })}>
            <option value="">All Roles</option>
            {roles.map((role) => <option key={role} value={role}>{role}</option>)}
          </select>
        </div>

        {(data?.interviews || []).length === 0 ? (
          <div className="empty-state">
            <div>0</div>
            <h3>No interviews yet.</h3>
            <p>Start your first session and your history will appear here.</p>
            <button className="gradient-button" onClick={() => router.push('/interview/setup')}>Start your first session</button>
          </div>
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Job Role</th>
                    <th>Mode</th>
                    <th>Duration</th>
                    <th>Confidence (estimate)</th>
                    <th>Overall Score (estimate)</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {data.interviews.map((item) => (
                    <tr key={item._id}>
                      <td>{new Date(item.createdAt).toLocaleDateString()}</td>
                      <td>{item.jobRole}</td>
                      <td><span className={`mode-badge mode-badge--${item.mode}`}>{item.mode}</span></td>
                      <td>{Math.round(item.duration / 60)} min</td>
                      <td>{item.confidenceScore == null ? 'Not available' : `${item.confidenceScore}%`}</td>
                      <td>{item.overallScore == null ? 'Not available' : `${item.overallScore}%`}</td>
                      <td><Link href={`/interview/${item._id}/report`}>View Report</Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <button disabled={filters.page <= 1} onClick={() => setFilters({ ...filters, page: filters.page - 1 })}>Previous</button>
              <span>Page {data.page} of {data.totalPages}</span>
              <button disabled={filters.page >= data.totalPages} onClick={() => setFilters({ ...filters, page: filters.page + 1 })}>Next</button>
            </div>
          </>
        )}
      </section>
    </div>
  );
};

export default InterviewHistory;
