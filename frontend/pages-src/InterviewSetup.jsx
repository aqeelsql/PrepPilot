'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import api from '../config/api';
import Toast from '../components/Toast';

const formatFileSize = (bytes = 0) => `${(bytes / 1024 / 1024).toFixed(2)} MB`;

const InterviewSetup = () => {
  const [roles, setRoles] = useState([]);
  const [jobRole, setJobRole] = useState('');
  const [jobDescription, setJobDescription] = useState('');
  const [startDifficulty, setStartDifficulty] = useState('medium');
  const [resume, setResume] = useState(null);
  const [existingResume, setExistingResume] = useState(null);
  const [useExisting, setUseExisting] = useState(true);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [toast, setToast] = useState(null);
  const router = useRouter();

  useEffect(() => {
    const load = async () => {
      try {
        const [rolesResponse, resumeResponse] = await Promise.all([
          api.get('/jobs/roles'),
          api.get('/user/resume'),
        ]);
        setRoles(rolesResponse.data);
        setExistingResume(resumeResponse.data);
      } catch (loadError) {
        setToast({ type: 'error', message: loadError.response?.data?.message || 'Unable to load setup data.' });
      }
    };

    load();
  }, []);

  const filteredRoles = useMemo(
    () => roles
      .filter((role) => role.toLowerCase().includes(jobRole.toLowerCase()) && role.toLowerCase() !== jobRole.toLowerCase())
      .slice(0, 8),
    [roles, jobRole]
  );

  const handleFile = (file) => {
    if (!file) return;
    if (!/\.(pdf|docx)$/i.test(file.name)) {
      setToast({ type: 'error', message: 'Only PDF or DOCX files are accepted.' });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setToast({ type: 'error', message: 'Resume must be 10MB or smaller.' });
      return;
    }
    setResume(file);
    setUseExisting(false);
  };

  const submit = async () => {
    const trimmedJobRole = jobRole.trim();
    if (!trimmedJobRole) {
      setError('Please enter a job role.');
      return;
    }

    setSubmitting(true);
    setError('');
    try {
      const formData = new FormData();
      formData.append('jobRole', trimmedJobRole);
      formData.append('jobDescription', jobDescription);
      formData.append('startDifficulty', startDifficulty);
      if (resume && !useExisting) formData.append('resumeFile', resume);

      const setupStartedAt = performance.now();
      const response = await api.post('/interview/setup', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      if (process.env.NODE_ENV !== 'production') {
        // Dev-only timing: the first question has no prefetch, so its full
        // generation (+ question judge) is inside this request.
        console.debug(`[PrepPilot timing] first question ready: ${Math.round(performance.now() - setupStartedAt)} ms (setup request, no prefetch)`);
      }
      sessionStorage.setItem('sessionId', response.data.sessionId);
      sessionStorage.removeItem('firstQuestion');
      sessionStorage.removeItem('totalQuestions');
      sessionStorage.removeItem('contextUsed');
      if (response.data.firstQuestion) {
        sessionStorage.setItem('firstQuestion', JSON.stringify(response.data.firstQuestion));
      }
      if (response.data.totalQuestions) {
        sessionStorage.setItem('totalQuestions', String(response.data.totalQuestions));
      }
      if (response.data.contextUsed) {
        sessionStorage.setItem('contextUsed', response.data.contextUsed);
      }
      router.push('/interview/mode');
    } catch (submitError) {
      setToast({ type: 'error', message: submitError.response?.data?.message || 'Unable to create interview.' });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="screen-stack">
      <Toast toast={toast} onClose={() => setToast(null)} />
      <section className="panel setup-panel">
        <div className="panel-header">
          <div>
            <p className="eyebrow">Step 1</p>
            <h2>Set up your interview</h2>
          </div>
        </div>

        <div className="form-grid">
          <label className="field">
            <span>Job Role</span>
            <input
              value={jobRole}
              onChange={(event) => {
                setJobRole(event.target.value);
                setError('');
              }}
              placeholder="Enter any job role, e.g. Frontend Developer"
            />
            {jobRole.trim() && filteredRoles.length > 0 && (
              <div className="dropdown-list">
                {filteredRoles.map((role) => (
                  <button
                    type="button"
                    key={role}
                    onClick={() => {
                      setJobRole(role);
                      setError('');
                    }}
                  >
                    {role}
                  </button>
                ))}
              </div>
            )}
            {error && <em className="field-error">{error}</em>}
          </label>

          <label className="field">
            <span>Starting difficulty</span>
            <select value={startDifficulty} onChange={(event) => setStartDifficulty(event.target.value)}>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
          </label>

          <label className="field">
            <span>Job Description</span>
            <textarea
              value={jobDescription}
              onChange={(event) => setJobDescription(event.target.value)}
              placeholder="Paste the job description to get more relevant questions..."
              rows={7}
            />
          </label>

          <div
            className="upload-zone"
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              handleFile(event.dataTransfer.files[0]);
            }}
          >
            <strong>Resume Upload</strong>
            <p>Drag a PDF or DOCX here, or browse. Max 10MB.</p>
            <input id="resume-upload" type="file" accept=".pdf,.docx" onChange={(event) => handleFile(event.target.files[0])} />
            <label htmlFor="resume-upload" className="secondary-button">Browse Files</label>

            {existingResume?.isActive && !resume && (
              <div className="file-chip">
                <span>{existingResume.fileName} - {formatFileSize(existingResume.fileSize)}</span>
                <button type="button" onClick={() => setUseExisting((value) => !value)}>
                  {useExisting ? 'Using existing' : 'Use existing'}
                </button>
              </div>
            )}

            {resume && (
              <div className="file-chip">
                <span>{resume.name} - {formatFileSize(resume.size)}</span>
                <button type="button" onClick={() => setResume(null)}>Remove</button>
              </div>
            )}
          </div>
        </div>

        <button className="gradient-button" disabled={!jobRole.trim() || submitting} onClick={submit}>
          {submitting ? 'Creating...' : 'Continue to Mode Selection'}
        </button>
      </section>
    </div>
  );
};

export default InterviewSetup;
