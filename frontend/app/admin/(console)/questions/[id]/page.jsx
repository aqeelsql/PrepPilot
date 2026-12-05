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
        <h2>Adaptive difficulty</h2>
        {!question.adaptiveTrace ? (
          <div className="admin-empty-state">This question predates adaptive difficulty, or planning it failed open — no trace was stored.</div>
        ) : (
          <>
            {question.adaptiveNote && <p>{question.adaptiveNote}</p>}
            <table className="admin-table">
              <tbody>
                <tr><td>Band</td><td>{question.adaptiveBand ?? '—'}</td></tr>
                <tr><td>Applied</td><td>{question.adaptiveTrace.applied ? 'Yes' : `No${question.adaptiveTrace.reason ? ` (${question.adaptiveTrace.reason})` : ''}`}</td></tr>
                <tr><td>Scores considered</td><td>{question.adaptiveTrace.scores_considered?.length ? question.adaptiveTrace.scores_considered.join(', ') : '—'}</td></tr>
                <tr><td>Average</td><td>{question.adaptiveTrace.average ?? '—'}</td></tr>
                <tr><td>Skipped (unevaluated)</td><td>{question.adaptiveTrace.skipped_unevaluated ?? '—'}</td></tr>
                <tr><td>Evaluation wait timed out</td><td>{question.adaptiveTrace.wait_timed_out ? 'Yes' : 'No'}</td></tr>
                <tr><td>First question</td><td>{question.adaptiveTrace.is_first_question ? 'Yes' : 'No'}</td></tr>
                <tr><td>Start difficulty</td><td>{question.adaptiveTrace.start_difficulty ?? '—'}</td></tr>
                <tr><td>Instruction added to prompt</td><td>{question.adaptiveTrace.instruction || '—'}</td></tr>
              </tbody>
            </table>

            <h3>Difficulty check</h3>
            <p>Status: {question.difficultyCheck?.status ?? 'not_checked'}{question.difficultyCheck?.retries ? ` (${question.difficultyCheck.retries} retr${question.difficultyCheck.retries === 1 ? 'y' : 'ies'})` : ''}</p>
            {!question.difficultyCheck?.attempts?.length ? (
              <div className="admin-empty-state">No difficulty-checked attempts for this question.</div>
            ) : (
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>Attempt</th>
                    <th>Question text</th>
                    <th>Passed relevance</th>
                    <th>Difficulty match</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {question.difficultyCheck.attempts.map((row, index) => (
                    <tr key={index}>
                      <td>{row.attempt}</td>
                      <td>{row.question}</td>
                      <td>{row.passed_relevance === null ? '—' : row.passed_relevance ? 'Yes' : 'No'}</td>
                      <td>{row.difficulty_match === null ? '—' : row.difficulty_match ? 'Yes' : 'No'}</td>
                      <td>{row.reason || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </section>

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
