'use client';

import React, { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import api from '../../../../../config/api';
import ConfirmDialog from '../../../../../components/admin/ConfirmDialog';
import Toast from '../../../../../components/Toast';

const AdminQuestionDetailPage = () => {
  const { id } = useParams();
  const [question, setQuestion] = useState(null);
  const [error, setError] = useState('');
  const [toast, setToast] = useState(null);
  const [pendingAction, setPendingAction] = useState(null);

  const load = () => {
    api
      .get(`/admin/questions/${id}`)
      .then((response) => setQuestion(response.data))
      .catch((err) => setError(err.response?.data?.message || 'Unable to load this question.'));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const runAction = async () => {
    try {
      if (pendingAction === 'flag') await api.patch(`/admin/questions/${id}`, { flagged: !question.flagged });
      if (pendingAction === 'disable') await api.patch(`/admin/questions/${id}`, { disabled: !question.disabled });
      setToast({ type: 'success', message: 'Updated.' });
      load();
    } catch (err) {
      setToast({ type: 'error', message: err.response?.data?.message || 'Update failed.' });
    } finally {
      setPendingAction(null);
    }
  };

  if (error) return <div className="admin-error-banner">{error}</div>;
  if (!question) return <div className="admin-skeleton-row" />;

  return (
    <div>
      <Toast toast={toast} onClose={() => setToast(null)} />
      <div className="admin-page-header">
        <div>
          <h1>Question #{question.order}</h1>
          <p>{question.questionText}</p>
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          <button type="button" className="admin-button admin-button--ghost" onClick={() => setPendingAction('flag')}>
            {question.flagged ? 'Unflag' : 'Flag'}
          </button>
          <button type="button" className="admin-button admin-button--danger" onClick={() => setPendingAction('disable')}>
            {question.disabled ? 'Enable' : 'Disable'}
          </button>
        </div>
      </div>

      <section className="admin-card">
        <h2>Judge verdicts</h2>
        {question.judgements.length === 0 ? (
          <div className="admin-empty-state">No judge attempts were logged for this question.</div>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>Attempt</th>
                <th>Passed</th>
                <th>Fallback</th>
                <th>Reason</th>
                <th>Model</th>
                <th>When</th>
              </tr>
            </thead>
            <tbody>
              {question.judgements.map((row, index) => (
                <tr key={index}>
                  <td>{row.attempt}</td>
                  <td>{row.passed === null ? '—' : row.passed ? 'Yes' : 'No'}</td>
                  <td>{row.usedFallback ? 'Yes' : 'No'}</td>
                  <td>{row.reason || row.error || '—'}</td>
                  <td>{row.model}</td>
                  <td>{row.createdAt ? new Date(row.createdAt).toLocaleString() : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <ConfirmDialog
        open={Boolean(pendingAction)}
        title={pendingAction === 'flag' ? 'Change flag status?' : 'Change disabled status?'}
        message="This only changes the admin-visible flag on this question; it does not affect any session already using it."
        onCancel={() => setPendingAction(null)}
        onConfirm={runAction}
      />
    </div>
  );
};

export default AdminQuestionDetailPage;
