'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import api from '../config/api';
import AnswerFeedbackCard from '../components/AnswerFeedbackCard';
import SkeletonLoader from '../components/SkeletonLoader';

const scoreClass = (value) => (value == null ? '' : value > 75 ? 'score-good' : value > 50 ? 'score-warning' : 'score-danger');
const formatDuration = (seconds = 0) => `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
// Eye contact/posture are real camera measurements, or null when the camera
// wasn't used — never shown as 0 or as an estimate.
const visionStat = (value) => (value == null ? 'Not available (camera not used)' : `${value}%`);

// Real formulas over measurements; Content (legacy field `answerQuality`)
// comes from the per-answer LLM evaluation.
const SCORE_LABELS = { confidence: 'confidence (estimate)', communication: 'communication (estimate)', answerQuality: 'content (AI estimate)' };
const EVALUATION_DEPENDENT = new Set(['communication', 'answerQuality']);
const SUMMARY_REFRESH_MS = 3000;
const scoreText = (value, pending = false) => {
  if (pending) return 'Evaluating...';
  return value == null ? 'Not available' : `${value}%`;
};

const ReportSummary = () => {
  const { sessionId } = useParams();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    let timer = null;
    const load = async () => {
      try {
        const response = await api.get(`/interview/${sessionId}/summary`);
        if (cancelled) return;
        setSummary(response.data);
        // Answer evaluations still running: refresh until they land.
        if (response.data?.evaluationPending) timer = window.setTimeout(load, SUMMARY_REFRESH_MS);
      } catch (error) {
        console.error(error);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [sessionId]);

  if (loading) return <SkeletonLoader rows={4} />;
  if (!summary) return <div className="panel">Summary not found.</div>;

  const pending = Boolean(summary.evaluationPending);

  return (
    <div className="summary-page">
      <section className="panel summary-card">
        <p className="eyebrow">Interview Complete</p>
        <h2>Interview Complete</h2>
        <p>
          {summary.jobRole} - <span className={`mode-badge mode-badge--${summary.mode}`}>{summary.mode}</span> - {new Date(summary.createdAt).toLocaleDateString()}
        </p>

        <div className="score-ring" style={{ '--score': `${pending ? 0 : summary.overallScore ?? 0}%` }}>
          <strong>{scoreText(summary.overallScore, pending)}</strong>
          <span>Overall Score (estimate)</span>
        </div>

        <div className="score-pill-row">
          {Object.entries(summary.scores).map(([label, value]) => (
            <span className={`score-pill ${scoreClass(value)}`} key={label}>
              {SCORE_LABELS[label] || label}: {scoreText(value, pending && EVALUATION_DEPENDENT.has(label))}
            </span>
          ))}
        </div>

        <div className="stats-grid stats-grid--six">
          <article><strong>{summary.stats.questionsAnswered}</strong><span>Questions Answered</span></article>
          <article><strong>{formatDuration(summary.duration)}</strong><span>Duration</span></article>
          <article><strong>{summary.stats.fillerWords}</strong><span>Filler Words</span></article>
          <article><strong>{visionStat(summary.stats.avgEyeContact)}</strong><span>Eye Contact</span></article>
          <article><strong>{summary.stats.speechPace == null ? 'Not available' : `${summary.stats.speechPace} WPM`}</strong><span>Speech Pace (avg)</span></article>
          <article><strong>{visionStat(summary.stats.postureScore)}</strong><span>Posture Score</span></article>
        </div>

        <blockquote className="feedback-box">
          {summary.feedbackMessage || (pending ? 'Evaluating your answers...' : 'Not enough data for a recommendation yet.')}
        </blockquote>

        <div className="summary-weaknesses">
          <p className="eyebrow">Weaknesses (AI estimate)</p>
          {summary.weaknesses?.length ? (
            summary.weaknesses.map((item) => (
              <p key={item}><span className="inline-status inline-status--danger">Needs work</span> {item}</p>
            ))
          ) : (
            <p className="muted">{pending ? 'Evaluating...' : 'Not enough data'}</p>
          )}
        </div>

        <div className="button-row">
          <Link className="gradient-button" href={`/interview/${sessionId}/report`}>View Detailed Report</Link>
          <Link className="secondary-button" href="/dashboard">Back to Dashboard</Link>
        </div>
      </section>

      {Array.isArray(summary.answers) && summary.answers.length > 0 && (
        <section className="panel summary-transcript-card">
          <p className="eyebrow">Saved Transcript</p>
          <h3>Your Answers and Feedback</h3>
          <div className="summary-answer-list">
            {summary.answers.map((item) => (
              <article className="summary-answer-item" key={`${item.question}-${item.questionText}`}>
                <p className="accordion-answer-label">Question {item.question}</p>
                <h4>{item.questionText}</h4>
                <p className="accordion-answer-text">
                  {item.answerText || <em className="muted">No answer recorded.</em>}
                </p>
                <AnswerFeedbackCard evaluation={item.evaluation} />
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};

export default ReportSummary;
