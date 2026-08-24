'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import api from '../config/api';
import SkeletonLoader from '../components/SkeletonLoader';

const scoreClass = (value) => (value > 75 ? 'score-good' : value > 50 ? 'score-warning' : 'score-danger');
const formatDuration = (seconds = 0) => `${Math.floor(seconds / 60)}m ${seconds % 60}s`;

// None of these are backed by a real content/vision analysis model —
// labeled as estimates rather than presented as measured.
const SCORE_LABELS = { confidence: 'confidence (est.)', communication: 'communication (est.)', answerQuality: 'answer quality (est.)' };

const ReportSummary = () => {
  const { sessionId } = useParams();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const load = async () => {
      try {
        const response = await api.get(`/interview/${sessionId}/summary`);
        setSummary(response.data);
      } catch (error) {
        console.error(error);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [sessionId]);

  if (loading) return <SkeletonLoader rows={4} />;
  if (!summary) return <div className="panel">Summary not found.</div>;

  return (
    <div className="summary-page">
      <section className="panel summary-card">
        <p className="eyebrow">Interview Complete</p>
        <h2>Interview Complete</h2>
        <p>
          {summary.jobRole} - <span className={`mode-badge mode-badge--${summary.mode}`}>{summary.mode}</span> - {new Date(summary.createdAt).toLocaleDateString()}
        </p>

        <div className="score-ring" style={{ '--score': `${summary.overallScore}%` }}>
          <strong>{summary.overallScore}%</strong>
          <span>Overall Score (Est.)</span>
        </div>

        <div className="score-pill-row">
          {Object.entries(summary.scores).map(([label, value]) => (
            <span className={`score-pill ${scoreClass(value)}`} key={label}>{SCORE_LABELS[label] || label}: {value}%</span>
          ))}
        </div>

        <div className="stats-grid stats-grid--six">
          <article><strong>{summary.stats.questionsAnswered}</strong><span>Questions Answered</span></article>
          <article><strong>{formatDuration(summary.duration)}</strong><span>Duration</span></article>
          <article><strong>{summary.stats.fillerWords}</strong><span>Filler Words</span></article>
          <article><strong>{summary.stats.avgEyeContact}%</strong><span>Eye Contact (Est.)</span></article>
          <article><strong>{summary.stats.speechPace}</strong><span>Speech Pace</span></article>
          <article><strong>{summary.stats.postureScore}%</strong><span>Posture Score (Est.)</span></article>
        </div>

        <blockquote className="feedback-box">{summary.feedbackMessage}</blockquote>

        <div className="button-row">
          <Link className="gradient-button" href={`/interview/${sessionId}/report`}>View Detailed Report</Link>
          <Link className="secondary-button" href="/dashboard">Back to Dashboard</Link>
        </div>
      </section>

      {Array.isArray(summary.answers) && summary.answers.length > 0 && (
        <section className="panel summary-transcript-card">
          <p className="eyebrow">Saved Transcript</p>
          <h3>Your Answer Transcript</h3>
          <div className="summary-answer-list">
            {summary.answers.map((item) => (
              <article className="summary-answer-item" key={`${item.question}-${item.questionText}`}>
                <p className="accordion-answer-label">Question {item.question}</p>
                <h4>{item.questionText}</h4>
                <p className="accordion-answer-text">
                  {item.answerText || <em className="muted">No answer recorded.</em>}
                </p>
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};

export default ReportSummary;
