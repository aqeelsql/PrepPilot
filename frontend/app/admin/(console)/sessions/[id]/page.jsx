'use client';

import React, { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import api from '../../../../../config/api';

const pct = (value) => (value === null || value === undefined ? 'N/A' : `${value}%`);

const AdminSessionDetailPage = () => {
  const { id } = useParams();
  const [session, setSession] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .get(`/admin/sessions/${id}`)
      .then((response) => setSession(response.data))
      .catch((err) => setError(err.response?.data?.message || 'Unable to load this session.'));
  }, [id]);

  if (error) return <div className="admin-error-banner">{error}</div>;
  if (!session) return <div className="admin-skeleton-row" />;

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>{session.jobRole}</h1>
          <p>
            {session.mode} · {session.status} · {session.createdAt ? new Date(session.createdAt).toLocaleString() : '—'}
          </p>
        </div>
      </div>

      <section className="admin-card">
        <h2>Scores</h2>
        <div className="admin-kpi-grid">
          <div className="admin-kpi-card"><span>Overall</span><strong>{pct(session.overallScore)}</strong></div>
          <div className="admin-kpi-card"><span>Content</span><strong>{pct(session.answerQuality)}</strong></div>
          <div className="admin-kpi-card"><span>Communication</span><strong>{pct(session.communicationScore)}</strong></div>
          <div className="admin-kpi-card"><span>Confidence</span><strong>{pct(session.confidenceScore)}</strong></div>
        </div>
      </section>

      <section className="admin-card">
        <h2>Questions &amp; answers</h2>
        {session.questionBreakdown.length === 0 ? (
          <div className="admin-empty-state">No questions were shown in this session.</div>
        ) : (
          session.questionBreakdown.map((item) => (
            <div key={item.question} style={{ marginBottom: 20, paddingBottom: 16, borderBottom: '1px solid var(--a-border)' }}>
              <strong>
                Q{item.question}: {item.questionText}
              </strong>
              {item.answered ? (
                <>
                  <div className="admin-transcript" style={{ marginTop: 8 }}>{item.answerText || '—'}</div>
                  <table className="admin-kv-table">
                    <tbody>
                      <tr><td>Content score</td><td>{pct(item.answerScore)}</td></tr>
                      <tr><td>Confidence</td><td>{pct(item.confidenceLevel)}</td></tr>
                      <tr><td>Communication</td><td>{pct(item.communicationScore)}</td></tr>
                      <tr><td>Overall</td><td>{pct(item.overallScore)}</td></tr>
                      <tr><td>Speech pace</td><td>{item.wpm ? `${item.wpm} wpm` : '—'}</td></tr>
                      <tr><td>Feedback</td><td>{item.feedbackNote || '—'}</td></tr>
                      {item.vision && (
                        <tr>
                          <td>Vision</td>
                          <td>
                            eye contact {item.vision.eyeContact}% · nervousness {item.vision.nervousness}% · face visible {item.vision.faceVisible}%
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </>
              ) : (
                <p style={{ color: 'var(--a-muted)', marginTop: 8 }}>{item.feedbackNote || 'Not answered.'}</p>
              )}
            </div>
          ))
        )}
      </section>
    </div>
  );
};

export default AdminSessionDetailPage;
