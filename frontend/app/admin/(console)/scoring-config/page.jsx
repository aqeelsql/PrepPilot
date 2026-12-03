'use client';

import React, { useEffect, useState } from 'react';
import api from '../../../../config/api';

const weightRows = (weights) => Object.entries(weights || {}).map(([key, value]) => `${key}: ${value}`).join(', ');

const AdminScoringConfigPage = () => {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .get('/admin/scoring-config')
      .then((response) => setConfig(response.data))
      .catch((err) => setError(err.response?.data?.message || 'Unable to load the scoring configuration.'));
  }, []);

  if (error) return <div className="admin-error-banner">{error}</div>;
  if (!config) return <div className="admin-skeleton-row" />;

  return (
    <div>
      <div className="admin-page-header">
        <div>
          <h1>Scoring Config</h1>
          <p>Read-only — these are design parameters defined in the backend's scoring code, not database values.</p>
        </div>
      </div>

      <section className="admin-card">
        <h2>Weights</h2>
        <table className="admin-kv-table">
          <tbody>
            <tr><td>Content</td><td>{weightRows(config.contentWeights)}</td></tr>
            <tr><td>Communication</td><td>{weightRows(config.communicationWeights)}</td></tr>
            <tr><td>Confidence</td><td>{weightRows(config.confidenceWeights)}</td></tr>
            <tr><td>Overall</td><td>{weightRows(config.overallWeights)}</td></tr>
          </tbody>
        </table>
      </section>

      <section className="admin-card">
        <h2>Thresholds</h2>
        <table className="admin-kv-table">
          <tbody>
            <tr><td>Minimum coverage</td><td>{config.minCoverage}</td></tr>
            <tr><td>Weak component threshold</td><td>{config.weakComponentThreshold}</td></tr>
            <tr><td>Critical component threshold</td><td>{config.criticalComponentThreshold}</td></tr>
            <tr><td>Pace range (wpm)</td><td>{config.paceRange.low} – {config.paceRange.high}</td></tr>
            <tr><td>Off-topic content cap</td><td>{config.offTopicContentCap}</td></tr>
            <tr><td>Scoring version</td><td>{config.scoringVersion}</td></tr>
          </tbody>
        </table>
      </section>
    </div>
  );
};

export default AdminScoringConfigPage;
