'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import api from '../config/api';
import Toast from '../components/Toast';

const modes = [
  {
    id: 'tutor',
    icon: 'AI',
    title: 'AI Tutor Mode',
    description: 'Learn and improve with real-time guidance',
    features: ['Real-time coaching', 'Posture and eye contact tips', 'Speech pace guidance', 'Adaptive difficulty', 'No scoring/report'],
  },
  {
    id: 'mock',
    icon: 'MI',
    title: 'Mock Interview Mode',
    description: 'Simulate a real interview under pressure',
    features: ['Real interview pressure', 'Strict time limits', 'No hints or coaching', 'Adaptive difficulty', 'Full performance report'],
  },
];

const getStoredFirstQuestion = () => {
  try {
    const stored = sessionStorage.getItem('firstQuestion');
    return stored ? JSON.parse(stored) : null;
  } catch {
    sessionStorage.removeItem('firstQuestion');
    return null;
  }
};

const audioCacheKey = (sessionId, questionId) => `questionAudio:${sessionId}:${questionId}`;

const getCachedQuestionAudio = (sessionId, questionId) => {
  try {
    return sessionStorage.getItem(audioCacheKey(sessionId, questionId));
  } catch {
    return null;
  }
};

const setCachedQuestionAudio = (sessionId, questionId, value) => {
  try {
    sessionStorage.setItem(audioCacheKey(sessionId, questionId), value);
  } catch {
    sessionStorage.removeItem(audioCacheKey(sessionId, questionId));
  }
};

const wait = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

const prefetchQuestionAudio = async (sessionId, question) => {
  const questionId = question?.questionId;
  if (!sessionId || !questionId || getCachedQuestionAudio(sessionId, questionId)) return;

  try {
    const response = await api.get(`/interview/${sessionId}/questions/${questionId}/audio`, {
      timeout: 12000,
    });
    const audioBase64 = response.data.audioBase64 || response.data.audio_base64;
    if (!audioBase64) return;
    setCachedQuestionAudio(
      sessionId,
      questionId,
      JSON.stringify({ audioBase64, mimeType: response.data.mimeType || 'audio/wav' })
    );
  } catch {
    // The live screen will request Deepgram audio again if prefetch fails.
  }
};

const ModeSelection = () => {
  const [selectedMode, setSelectedMode] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [toast, setToast] = useState(null);
  const [showReadyConfirm, setShowReadyConfirm] = useState(false);
  const prefetchedQuestionRef = useRef('');
  const router = useRouter();

  useEffect(() => {
    const sessionId = sessionStorage.getItem('sessionId');
    const firstQuestion = getStoredFirstQuestion();
    const questionKey = firstQuestion?.questionId || '';
    if (!sessionId || !questionKey || prefetchedQuestionRef.current === questionKey) return;
    prefetchedQuestionRef.current = questionKey;
    prefetchQuestionAudio(sessionId, firstQuestion);
  }, []);

  const startInterview = async () => {
    const sessionId = sessionStorage.getItem('sessionId');
    if (!sessionId) {
      setToast({ type: 'error', message: 'Please create an interview setup first.' });
      router.push('/interview/setup');
      return;
    }

    setSubmitting(true);
    try {
      const response = await api.patch(`/interview/${sessionId}/mode`, { mode: selectedMode });
      sessionStorage.setItem('mode', selectedMode);
      if (response.data.firstQuestion) {
        sessionStorage.setItem('firstQuestion', JSON.stringify(response.data.firstQuestion));
      }
      if (response.data.totalQuestions) {
        sessionStorage.setItem('totalQuestions', String(response.data.totalQuestions));
      }
      if (response.data.contextUsed) {
        sessionStorage.setItem('contextUsed', response.data.contextUsed);
      }
      const firstQuestion = response.data.firstQuestion || getStoredFirstQuestion();
      await Promise.race([
        prefetchQuestionAudio(sessionId, firstQuestion),
        wait(2800),
      ]);
      router.push(`/interview/session?mode=${selectedMode}`);
    } catch (error) {
      setToast({ type: 'error', message: error.response?.data?.message || 'Unable to start interview.' });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="screen-stack">
      <Toast toast={toast} onClose={() => setToast(null)} />
      <section className="mode-select-grid">
        {modes.map((mode) => (
          <button
            key={mode.id}
            className={`mode-card-large ${selectedMode === mode.id ? 'mode-card-large--active' : ''}`}
            onClick={() => setSelectedMode(mode.id)}
          >
            <span className="mode-icon">{mode.icon}</span>
            <h2>{mode.title}</h2>
            <p>{mode.description}</p>
            <ul>
              {mode.features.map((feature) => (
                <li key={feature}>{feature}</li>
              ))}
            </ul>
          </button>
        ))}
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>Mode Comparison</h3>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Feature</th>
                <th>Tutor Mode</th>
                <th>Mock Mode</th>
              </tr>
            </thead>
            <tbody>
              <tr><td>Real-time feedback</td><td><span className="badge badge--success">Yes</span></td><td><span className="badge badge--danger">No</span></td></tr>
              <tr><td>Performance report</td><td><span className="badge badge--danger">No</span></td><td><span className="badge badge--success">Yes</span></td></tr>
              <tr><td>Time constraints</td><td>Flexible</td><td>Strict</td></tr>
              <tr><td>Coaching tips</td><td><span className="badge badge--success">Yes</span></td><td><span className="badge badge--danger">No</span></td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <button
        className="gradient-button action-right"
        disabled={!selectedMode || submitting}
        onClick={() => setShowReadyConfirm(true)}
      >
        {submitting ? 'Starting...' : 'Start Interview'}
      </button>

      {showReadyConfirm && (
        <div className="modal-backdrop">
          <div className="modal-card">
            <h3>Ready to start?</h3>
            <p>
              Once you confirm, you'll go straight into the interview — questions are read aloud and your
              camera/mic start automatically, no further setup needed.
            </p>
            <div className="button-row">
              <button className="secondary-button" onClick={() => setShowReadyConfirm(false)} disabled={submitting}>
                Not yet
              </button>
              <button
                className="gradient-button"
                disabled={submitting}
                onClick={() => {
                  setShowReadyConfirm(false);
                  startInterview();
                }}
              >
                {submitting ? 'Starting...' : "Yes, I'm ready"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default ModeSelection;
