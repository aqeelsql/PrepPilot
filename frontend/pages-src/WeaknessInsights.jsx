'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import api from '../config/api';
import SkeletonLoader from '../components/SkeletonLoader';

const statusLabel = {
  critical: 'Critical',
  improving: 'Warning',
  good: 'Good',
};

// Confidence is a formula over measurements (backend shared/scoring.py),
// labeled as an estimate. Filler words (Track 2 speech analysis) and eye
// contact (camera, averaged over tracked sessions only; null when none
// were tracked) are direct measurements, so they're left unlabeled.
const ESTIMATED_INDICATOR_AREAS = new Set(['Confidence Variation']);
const indicatorLabel = (area) => (ESTIMATED_INDICATOR_AREAS.has(area) ? `${area} (estimate)` : area);

const WeaknessInsights = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();

  useEffect(() => {
    const load = async () => {
      try {
        const response = await api.get('/insights');
        setData(response.data);
      } catch (error) {
        console.error(error);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  if (loading) return <SkeletonLoader rows={5} />;

  const chartConfigs = [
    ['Eye Contact Trend', data?.trends?.eyeContact || [], 'value', '#02a95c'],
    ['Filler Words per Session', data?.trends?.fillerWords || [], 'count', '#c98505'],
    ['Looking Away (per answer)', data?.trends?.lookAway || [], 'value', '#d94d2f'],
    // Legacy key `variance`: std of per-answer Confidence within each session, in points.
    ['Confidence variation (points)', data?.trends?.confidenceVolatility || [], 'variance', '#276ef1'],
  ];

  return (
    <div className="screen-stack">
      <section className="hero-panel">
        <div>
          <p className="eyebrow">Insights</p>
          <h2>Based on your last {data?.trends?.eyeContact?.length || 0} sessions</h2>
          <p>Track the patterns that quietly shape your interview performance.</p>
        </div>
        <button className="gradient-button" onClick={() => router.push('/interview/setup')}>Practice These Areas Now</button>
      </section>

      <section className="stats-grid">
        {(data?.indicators || []).map((indicator) => (
          <article className="stat-card" key={indicator.area}>
            <span>{indicatorLabel(indicator.area)}</span>
            <strong>{indicator.value ?? 'Not available (camera not used)'}</strong>
            {indicator.status && (
              <em className={`badge badge--${indicator.status === 'critical' ? 'danger' : indicator.status === 'good' ? 'success' : 'warning'}`}>
                {statusLabel[indicator.status]}
              </em>
            )}
            <p>{indicator.description}</p>
          </article>
        ))}
      </section>

      <section className="chart-grid">
        {chartConfigs.map(([title, chartData, key, color]) => (
          <article className="panel" key={title}>
            <h3>{title}</h3>
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={chartData}>
                <CartesianGrid stroke="#dce8e1" />
                <XAxis dataKey="session" stroke="#63736d" />
                <YAxis stroke="#63736d" />
                <Tooltip contentStyle={{ background: '#ffffff', border: '1px solid #d9e8de', color: '#10231f' }} />
                {/* connectNulls: sessions without camera data have a null
                    eye-contact value — skip them instead of plotting 0. */}
                <Line type="monotone" dataKey={key} stroke={color} strokeWidth={3} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </article>
        ))}
      </section>

      <section className="screen-stack">
        {(data?.weaknesses || []).map((weakness) => (
          <article className="panel weakness-card" key={`${weakness.title}-${weakness.description}`}>
            <span className={`badge ${weakness.severity === 'critical' ? 'badge--danger' : 'badge--warning'}`}>{weakness.severity}</span>
            <h3>{weakness.title}</h3>
            <p>{weakness.description}</p>
            <strong>Recommendation: {weakness.recommendation}</strong>
          </article>
        ))}
      </section>
    </div>
  );
};

export default WeaknessInsights;
