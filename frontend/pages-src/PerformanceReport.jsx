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
import SkeletonLoader from '../components/SkeletonLoader';

const colors = ['#02a95c', '#276ef1', '#f3b83f', '#d94d2f'];

const chartTooltipStyle = {
  background: '#ffffff',
  border: '1px solid #d9e8de',
  borderRadius: '10px',
  color: '#10231f',
};

// None of these are backed by a real content/vision analysis model —
// labeled as estimates rather than presented as measured.
const SCORE_LABELS = { confidence: 'confidence (est.)', communication: 'communication (est.)', answerQuality: 'answer quality (est.)' };

const PerformanceReport = () => {
  const { sessionId } = useParams();
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [openItems, setOpenItems] = useState(new Set());

  useEffect(() => {
    const load = async () => {
      try {
        const response = await api.get(`/interview/${sessionId}/report`);
        setReport(response.data);
        // Open all items by default so every Q&A pair is visible immediately.
        if (Array.isArray(response.data?.questionBreakdown)) {
          setOpenItems(new Set(response.data.questionBreakdown.map((_, i) => i)));
        }
      } catch (error) {
        console.error(error);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [sessionId]);

  const toggleItem = (index) => {
    setOpenItems((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  if (loading) return <SkeletonLoader rows={6} />;
  if (!report) return <div className="panel">Report not found.</div>;

  const emotionData = Object.entries(report.emotionDistribution).map(([name, value]) => ({ name, value }));
  const sessionDate = new Date(report.sessionMeta.date).toLocaleString();
  const sessionMinutes = Math.round(report.sessionMeta.duration / 60);

  return (
    <div className="screen-stack">
      <section className="hero-panel">
        <div>
          <p className="eyebrow">{report.sessionMeta.mode} interview</p>
          <h2>{report.sessionMeta.jobRole}</h2>
          <p>{sessionDate} - {sessionMinutes} min</p>
        </div>
        <div className="button-row">
          <span className="overall-badge">{report.overallScore}% Overall (Est.)</span>
          <button className="secondary-button" onClick={() => console.log('Export PDF requested')}>Export PDF</button>
          <button className="secondary-button" onClick={() => console.log('Share requested')}>Share</button>
        </div>
      </section>

      <section className="stats-grid">
        {Object.entries(report.scores).map(([label, value]) => (
          <article className="stat-card" key={label}>
            <span>{SCORE_LABELS[label] || label}</span>
            <strong>{value}%</strong>
          </article>
        ))}
      </section>

      <section className="chart-grid">
        <article className="panel">
          <h3>Confidence Trend (Est.)</h3>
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
          <h3>Emotion Distribution{report.visionTracked ? '' : ' (Est.)'}</h3>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie dataKey="value" data={emotionData} outerRadius={82} label>
                {emotionData.map((entry, index) => <Cell key={entry.name} fill={colors[index % colors.length]} />)}
              </Pie>
              <Legend />
              <Tooltip contentStyle={chartTooltipStyle} />
            </PieChart>
          </ResponsiveContainer>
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
          <h3>Answer Quality per Question (Est.)</h3>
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

      <section className="two-column">
        <article className="panel list-panel">
          <h3>Strengths (Est.)</h3>
          {report.strengths.map((item) => (
            <p key={item}><span className="inline-status inline-status--good">Good</span> {item}</p>
          ))}
        </article>
        <article className="panel list-panel">
          <h3>Weaknesses (Est.)</h3>
          {report.weaknesses.map((item) => (
            <p key={item}><span className="inline-status inline-status--danger">Needs work</span> {item}</p>
          ))}
        </article>
      </section>

      <section className="panel list-panel">
        <h3>Personalized Recommendations (Est.)</h3>
        {report.recommendations.map((item, index) => (
          <p key={item}><span className="inline-status inline-status--warning">{index + 1}</span> {item}</p>
        ))}
      </section>

      <section className="panel accordion-list">
        <h3>Question-by-Question Breakdown</h3>
        {report.questionBreakdown.map((item, index) => (
          <div className="accordion-item" key={item.question}>
            <button onClick={() => toggleItem(index)}>
              <span>Q{item.question}: {item.questionText}</span>
              <strong>{item.answered === false ? 'Not answered' : `${item.answerScore}% (Est.)`}</strong>
            </button>
            {openItems.has(index) && (
              <div className="accordion-body">
                <div className="accordion-score-row">
                  {item.answered === false ? (
                    <span className="badge badge--warning">Not answered</span>
                  ) : (
                    <>
                      <span className="badge badge--success">Score (Est.) {item.answerScore}%</span>
                      <span className="badge badge--success">Confidence (Est.) {item.confidenceLevel}%</span>
                      {item.wpm !== null && item.wpm !== undefined && (
                        <span className="badge badge--success">{item.wpm} WPM</span>
                      )}
                    </>
                  )}
                </div>
                <div className="accordion-answer-block">
                  <p className="accordion-answer-label">Your Answer</p>
                  <p className="accordion-answer-text">
                    {item.answerText ? item.answerText : <em className="muted">No answer recorded.</em>}
                  </p>
                </div>
                <div className="accordion-feedback-block">
                  <p className="accordion-answer-label">Feedback</p>
                  <p>{item.feedbackNote}</p>
                </div>
              </div>
            )}
          </div>
        ))}
      </section>
    </div>
  );
};

export default PerformanceReport;
