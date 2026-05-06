import React from 'react';
import { BrowserRouter as Router, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import ProtectedRoute from './components/ProtectedRoute';
import AppLayout from './components/AppLayout';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import Dashboard from './pages/Dashboard';
import InterviewSetup from './pages/InterviewSetup';
import ModeSelection from './pages/ModeSelection';
import InterviewSession from './pages/InterviewSession';
import ReportSummary from './pages/ReportSummary';
import PerformanceReport from './pages/PerformanceReport';
import InterviewHistory from './pages/InterviewHistory';
import WeaknessInsights from './pages/WeaknessInsights';
import Settings from './pages/Settings';
import './App.css';

function App() {
  return (
    <AuthProvider>
      <Router>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route element={<ProtectedRoute />}>
            <Route element={<AppLayout />}>
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/interview/setup" element={<InterviewSetup />} />
              <Route path="/interview/mode" element={<ModeSelection />} />
              <Route path="/interview/session" element={<InterviewSession />} />
              <Route path="/interview/:sessionId/summary" element={<ReportSummary />} />
              <Route path="/interview/:sessionId/report" element={<PerformanceReport />} />
              <Route path="/history" element={<InterviewHistory />} />
              <Route path="/insights" element={<WeaknessInsights />} />
              <Route path="/settings" element={<Navigate to="/settings/profile" replace />} />
              <Route path="/settings/profile" element={<Settings tab="profile" />} />
              <Route path="/settings/resume" element={<Settings tab="resume" />} />
              <Route path="/settings/security" element={<Settings tab="security" />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Router>
    </AuthProvider>
  );
}

export default App;
