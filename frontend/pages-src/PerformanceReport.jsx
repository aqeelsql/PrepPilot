'use client';

import React, { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import api from '../config/api';
import AnswerFeedbackCard from '../components/AnswerFeedbackCard';
import SkeletonLoader from '../components/SkeletonLoader';

const colors = ['#02a95c', '#276ef1', '#f3b83f', '#d94d2f'];

const chartTooltipStyle = {
  background: '#ffffff',
  border: '1px solid #d9e8de',
  borderRadius: '10px',
  color: '#10231f',
};

// Real formulas over measurements (backend shared/scoring.py); Content
// comes from the per-answer LLM evaluation. `answerQuality` is the legacy
// field name for Content.
const SCORE_LABELS = { confidence: 'Confidence (estimate)', communication: 'Communication (estimate)', answerQuality: 'Content (AI estimate)' };
// Scores that depend on the LLM evaluation (Communication uses its clarity
// rating) are provisional until it lands.
const EVALUATION_DEPENDENT = new Set(['communication', 'answerQuality', 'overall']);
// Adaptive difficulty (backend question_gen/adaptive.py); null/undefined
// when the feature was off for this question.
const ADAPTIVE_BAND_LABELS = { low: 'Low', mid: 'Mid', high: 'High' };
const REPORT_REFRESH_MS = 3000;
const RATING_LABELS = { relevance: 'Relevance', correctness: 'Correctness', completeness: 'Completeness', clarity: 'Clarity' };
const COMPONENT_LABELS = {
  s_fill: 'Filler words', s_pause: 'Long pauses', s_pace: 'Speaking pace', s_vocal: 'Vocal variety',
  s_clarity: 'Answer clarity', s_len: 'Answer length', s_lat: 'Response latency', s_hedge: 'Hedging',
  s_loud: 'Loudness', s_eye: 'Eye contact', s_calm: 'Calmness', s_post: 'Posture',
  relevance: 'Relevance', correctness: 'Correctness', completeness: 'Completeness',
};
const FLAG_LABELS = {
  vision_missing: 'No camera data', audio_missing: 'No audio analysis', non_answer: 'Non-answer',
  stt_failure: 'Transcription failed', evaluation_failed: 'AI evaluation failed',
};

// null => "Not available"; pending evaluation => "Evaluating..." (never a
// provisional number presented as final).
const scoreText = (value, pending = false, suffix = '%') => {
  if (pending) return 'Evaluating...';
  return value === null || value === undefined ? 'Not available' : `${value}${suffix}`;
};

const EVENT_LABELS = { gaze_away: 'Looked away', face_lost: 'Out of frame', posture_drift: 'Posture drift' };
const formatEvents = (events) =>
  Object.entries(EVENT_LABELS)
    .map(([key, label]) => {
      const event = events?.[key];
      if (!event) return null;
      return `${label} ${event.count}x${event.count ? ` (${Math.round(event.total_ms / 1000)} s)` : ''}`;
    })
    .filter(Boolean)
    .join(' · ');

const formatRaw = (raw) => {
  if (raw === null || raw === undefined) return '-';
  if (typeof raw === 'object') {
    return Object.entries(raw).map(([key, value]) => `${key} ${value ?? '-'}`).join(', ');
  }
  return String(raw);
};

const RatingBar = ({ label, value }) => (
  <p>
    <span className="rating-bar"><span style={{ width: `${value ? (value / 5) * 100 : 0}%` }} /></span>
    {label}: {value ?? 'Not available'}{value ? '/5' : ''}
  </p>
);

const ScoreBreakdown = ({ components }) => {
  const rows = Object.entries(components || {});
  if (!rows.length) return null;
  return (
    <div className="score-breakdown">
      <table>
        <thead>
          <tr><th>Component</th><th>Measured</th><th>Score</th><th>Weight</th><th>Points added</th></tr>
        </thead>
        <tbody>
          {rows.map(([name, row]) => (
            <tr key={name}>
              <td>{COMPONENT_LABELS[name] || name}</td>
              <td>{formatRaw(row.raw)}</td>
              <td>{row.score ?? 'n/a'}</td>
              <td>{Object.entries(row.weight || {}).map(([score, weight]) => `${score} ${weight}`).join(', ')}</td>
              <td>{Object.entries(row.contribution || {}).map(([score, points]) => `${score} ${points ?? 'n/a'}`).join(', ')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

const VISION_NOT_AVAILABLE = 'Not available (camera not used)';
const NERVOUSNESS_SUBSCORE_LABELS = { blink_rate: 'Blink rate', brow_tension: 'Brow tension', gaze_aversion: 'Looking away' };

const PerformanceReport = () => {
  const { sessionId } = useParams();
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [openItems, setOpenItems] = useState(new Set());

  useEffect(() => {
    let cancelled = false;
    let timer = null;
    const load = async (first) => {
      try {
        const response = await api.get(`/interview/${sessionId}/report`);
        if (cancelled) return;
        setReport(response.data);
        // Open all items by default so every Q&A pair is visible immediately.
        if (first && Array.isArray(response.data?.questionBreakdown)) {
          setOpenItems(new Set(response.data.questionBreakdown.map((_, i) => i)));
        }
        // Answer evaluations still running: refresh until they land (the
        // backend marks a lost evaluation failed after a couple of minutes).
        if (response.data?.evaluationPending) {
          timer = window.setTimeout(() => load(false), REPORT_REFRESH_MS);
        }
      } catch (error) {
        console.error(error);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load(true);
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [sessionId]);

  const toggleItem = (index) => {
    setOpenItems((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  // "Download as PDF" = the browser's own print-to-PDF (no extra dependency,
  // works everywhere, and prints exactly what's on screen). Every
  // accordion item must be open first, since a collapsed one never rendered
  // its body into the DOM for print to pick up.
  const handleExportPdf = () => {
    setOpenItems(new Set((report?.questionBreakdown || []).map((_, i) => i)));
    requestAnimationFrame(() => requestAnimationFrame(() => window.print()));
  };

  if (loading) return <SkeletonLoader rows={6} />;
  if (!report) return <div className="panel">Report not found.</div>;

  const emotionData = Object.entries(report.emotionDistribution || {}).map(([name, value]) => ({ name, value }));
  const sessionDate = new Date(report.sessionMeta.date).toLocaleString();
  const sessionMinutes = Math.round(report.sessionMeta.duration / 60);
  const pending = Boolean(report.evaluationPending);
  const averages = report.evaluationAverages || {};

  return (
    <div className="screen-stack">
      <section className="hero-panel">
        <div>
          <p className="eyebrow">{report.sessionMeta.mode} interview</p>
          <h2>{report.sessionMeta.jobRole}</h2>
          <p>{sessionDate} - {sessionMinutes} min</p>
        </div>
        <div className="button-row">
          <span className="overall-badge">{scoreText(report.overallScore, pending)} Overall (estimate)</span>
          <button className="secondary-button no-print" onClick={handleExportPdf}>Export PDF</button>
          <button className="secondary-button no-print" onClick={() => console.log('Share requested')}>Share</button>
        </div>
      </section>

      {report.gatedAnswers > 0 && (
        <p className="muted">
          {report.gatedAnswers} of {report.answersCounted} answers did not address the question. Overall is the
          average of the per-answer scores, and these answers count as 0.
        </p>
      )}

      <section className="stats-grid">
        {Object.entries(report.scores).map(([label, value]) => (
          <article className="stat-card" key={label}>
            <span>{SCORE_LABELS[label] || label}</span>
            <strong>{scoreText(value, pending && EVALUATION_DEPENDENT.has(label))}</strong>
          </article>
        ))}
      </section>

      <section className="chart-grid">
        <article className="panel">
          <h3>Confidence per Answer (estimate)</h3>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={report.confidenceTrend}>
              <CartesianGrid stroke="#dce8e1" />
              <XAxis dataKey="question" stroke="#63736d" />
              <YAxis stroke="#63736d" />
              <Tooltip contentStyle={chartTooltipStyle} />
              <Line type="monotone" dataKey="score" stroke="#02a95c" strokeWidth={3} />
            </LineChart>
          </ResponsiveContainer>
        </article>
        <article className="panel">
          <h3>Emotion Distribution</h3>
          {report.visionTracked ? (
            <ResponsiveContainer width="100%" height={240}>
              <PieChart>
                <Pie dataKey="value" data={emotionData} outerRadius={82} label>
                  {emotionData.map((entry, index) => <Cell key={entry.name} fill={colors[index % colors.length]} />)}
                </Pie>
                <Legend />
                <Tooltip contentStyle={chartTooltipStyle} />
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <p className="muted">{VISION_NOT_AVAILABLE}</p>
          )}
        </article>
        <article className="panel">
          <h3>Nervousness Estimate</h3>
          {report.visionEvents && (
            <p className="muted">Across {report.visionEvents.answers_with_camera} answers: {formatEvents(report.visionEvents)}</p>
          )}
          {report.nervousnessScore == null ? (
            <p className="muted">{VISION_NOT_AVAILABLE}</p>
          ) : (
            <>
              <p><strong>{report.nervousnessScore}%</strong></p>
              {report.nervousnessSubscores && (
                <ul>
                  {Object.entries(NERVOUSNESS_SUBSCORE_LABELS).map(([key, label]) => (
                    <li key={key}>{label}: {report.nervousnessSubscores[key] ?? 0}%</li>
                  ))}
                </ul>
              )}
              <p className="muted">
                A rule-based estimate from blink rate, brow tension and looking away from the camera.
                It is a practice cue, not emotion detection or a psychological assessment.
              </p>
            </>
          )}
        </article>
        <article className="panel">
          <h3>Speech Pace per Question</h3>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={report.speechPacePerQuestion}>
              <CartesianGrid stroke="#dce8e1" />
              <XAxis dataKey="question" stroke="#63736d" />
              <YAxis stroke="#63736d" />
              <Tooltip contentStyle={chartTooltipStyle} />
              <Bar dataKey="wpm" fill="#0b6b57" radius={[8, 8, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </article>
        <article className="panel">
          <h3>Content per Question (AI estimate)</h3>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={report.answerQualityPerQuestion}>
              <CartesianGrid stroke="#dce8e1" />
              <XAxis dataKey="question" stroke="#63736d" />
              <YAxis stroke="#63736d" />
              <Tooltip contentStyle={chartTooltipStyle} />
              <Bar dataKey="score" fill="#02a95c" radius={[8, 8, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </article>
      </section>

      <section className="panel">
        <h3>Answer Evaluation Averages (AI estimate)</h3>
        {pending ? (
          <p className="muted">Evaluating...</p>
        ) : (
          Object.entries(RATING_LABELS).map(([key, label]) => <RatingBar key={key} label={label} value={averages[key]} />)
        )}
      </section>

      <section className="two-column">
        <article className="panel list-panel">
          <h3>Strengths (AI estimate)</h3>
          {report.strengths.length ? report.strengths.map((item) => (
            <p key={item}><span className="inline-status inline-status--good">Good</span> {item}</p>
          )) : <p className="muted">{pending ? 'Evaluating...' : 'Not enough data'}</p>}
        </article>
        <article className="panel list-panel">
          <h3>Weaknesses (AI estimate)</h3>
          {report.weaknesses.length ? report.weaknesses.map((item) => (
            <p key={item}><span className="inline-status inline-status--danger">Needs work</span> {item}</p>
          )) : <p className="muted">{pending ? 'Evaluating...' : 'Not enough data'}</p>}
        </article>
      </section>

      <section className="panel list-panel">
        <h3>Personalized Recommendations (AI estimate)</h3>
        {report.recommendations.length ? report.recommendations.map((item, index) => (
          <p key={item}><span className="inline-status inline-status--warning">{index + 1}</span> {item}</p>
        )) : <p className="muted">{pending ? 'Evaluating...' : 'Not enough data'}</p>}
      </section>

      <section className="panel accordion-list">
        <h3>Question-by-Question Breakdown</h3>
        {report.questionBreakdown.map((item, index) => {
          const evaluation = item.evaluation || {};
          const itemPending = evaluation.status === 'pending';
          const metrics = item.metrics || {};
          // contentEvaluated is undefined on answers scored before this field
          // existed; treat that as "evaluated" (its real status already shows
          // correctly via scoreText), only === false is the new, explicit case.
          const contentNotEvaluated = !itemPending && item.scoring?.contentEvaluated === false;
          const overallGated = Boolean(item.scoring?.overall_gated);
          const contentBadgeText = contentNotEvaluated ? 'Content not evaluated' : `Content (AI estimate) ${scoreText(item.answerScore, itemPending)}`;
          return (
          <div className="accordion-item" key={item.question}>
            <button onClick={() => toggleItem(index)}>
              <span>
                Q{item.question}: {item.questionText}
                {ADAPTIVE_BAND_LABELS[item.adaptiveBand] && (
                  <span className="badge badge--success accordion-band-badge">
                    {ADAPTIVE_BAND_LABELS[item.adaptiveBand]} difficulty
                  </span>
                )}
              </span>
              <strong>{item.answered === false ? 'Not answered' : contentNotEvaluated ? 'Content not evaluated' : `Content ${scoreText(item.answerScore, itemPending)}`}</strong>
            </button>
            {openItems.has(index) && (
              <div className="accordion-body">
                <div className="accordion-score-row">
                  {item.answered === false ? (
                    <span className="badge badge--warning">Not answered</span>
                  ) : (
                    <>
                      <span className={`badge ${contentNotEvaluated ? 'badge--warning' : 'badge--success'}`}>{contentBadgeText}</span>
                      <span className="badge badge--success">Communication {scoreText(item.communicationScore, itemPending)}</span>
                      <span className="badge badge--success">Confidence {scoreText(item.confidenceLevel)}</span>
                      <span className="badge badge--success">Overall {scoreText(item.overallScore, itemPending)}</span>
                      {item.wpm !== null && item.wpm !== undefined && (
                        <span className="badge badge--success">{item.wpm} WPM</span>
                      )}
                      {(item.scoring?.flags || []).filter((flag) => FLAG_LABELS[flag]).map((flag) => (
                        <span className="badge badge--warning" key={flag}>{FLAG_LABELS[flag]}</span>
                      ))}
                    </>
                  )}
                </div>
                {overallGated && (
                  <p className="muted">Overall is 0 because the answer did not address the question.</p>
                )}
                {item.adaptiveNote && <p className="muted">{item.adaptiveNote}</p>}
                <div className="accordion-answer-block">
                  <p className="accordion-answer-label">Your Answer</p>
                  <p className="accordion-answer-text">
                    {item.answerText ? item.answerText : <em className="muted">No answer recorded.</em>}
                  </p>
                </div>
                {item.answered === false ? (
                  <div className="accordion-feedback-block">
                    <p className="accordion-answer-label">Feedback</p>
                    <p>{item.feedbackNote}</p>
                  </div>
                ) : (
                  <>
                    <AnswerFeedbackCard evaluation={evaluation} />
                    {evaluation.status === 'ok' && (
                      <div className="accordion-feedback-block">
                        <p className="accordion-answer-label">Ratings (AI estimate)</p>
                        {Object.entries(RATING_LABELS).map(([key, label]) => <RatingBar key={key} label={label} value={evaluation[key]} />)}
                        {evaluation.reason && <p className="muted">Relevance: {evaluation.reason}</p>}
                      </div>
                    )}
                  </>
                )}
                {item.answered !== false && (
                  <div className="accordion-feedback-block">
                    <p className="accordion-answer-label">Delivery measurements</p>
                    <p>
                      Words {metrics.word_count ?? '-'} · Fillers {metrics.filler_count ?? '-'}
                      {metrics.filler_rate != null && ` (${metrics.filler_rate.toFixed(1)} per 100 words)`}
                      {' '}· Hedges {metrics.hedge_count ?? '-'} · Long pauses {metrics.long_pause_count ?? 'Not available'}
                      {' '}· Response latency {metrics.latency_s != null ? `${metrics.latency_s.toFixed(1)} s` : 'Not available'}
                    </p>
                    <p>
                      Tone {metrics.tone ?? 'Not available'} · Pitch variation {metrics.pitch_st != null ? `${metrics.pitch_st} semitones` : 'Not available'}
                      {' '}· Energy variation {metrics.energy_cv ?? 'Not available'} · Loudness {metrics.loudness_dbfs != null ? `${metrics.loudness_dbfs} dBFS` : 'Not available'}
                    </p>
                    <p>
                      Camera:{' '}
                      {item.vision
                        ? `eye contact ${item.vision.eyeContact}% · nervousness estimate ${item.vision.nervousness}% · face visible ${item.vision.faceVisible}% · ${formatEvents(item.vision.events)}`
                        : 'Not available (no camera data for this answer)'}
                    </p>
                    <details>
                      <summary>How this score was calculated</summary>
                      <ScoreBreakdown components={item.scoring?.components} />
                      {item.scoring?.coverage && (
                        <p className="muted">
                          Evidence coverage: communication {item.scoring.coverage.communication}, confidence {item.scoring.coverage.confidence}
                          {' '}(scores need at least 0.5; missing inputs are dropped and the remaining weights rescaled).
                        </p>
                      )}
                    </details>
                  </div>
                )}
              </div>
            )}
          </div>
          );
        })}
      </section>
    </div>
  );
};

export default PerformanceReport;
