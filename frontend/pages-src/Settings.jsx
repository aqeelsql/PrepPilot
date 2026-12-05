'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import api from '../config/api';
import Toast from '../components/Toast';
import SkeletonLoader from '../components/SkeletonLoader';
import NavLink from '../components/NavLink';
import { useAuth } from '../context/AuthContext';

const formatFileSize = (bytes = 0) => `${(bytes / 1024 / 1024).toFixed(2)} MB`;

const strength = (password) => {
  const score = [password.length >= 8, /[A-Z]/.test(password), /[a-z]/.test(password), /\d/.test(password)].filter(Boolean).length;
  return ['weak', 'weak', 'fair', 'fair', 'strong'][score];
};

const Settings = ({ tab = 'profile' }) => {
  const { updateUser } = useAuth();
  const [profile, setProfile] = useState(null);
  const [resume, setResume] = useState(null);
  const [passwords, setPasswords] = useState({ currentPassword: '', newPassword: '', confirmPassword: '' });
  const [submitting, setSubmitting] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [toast, setToast] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [avatarMenuOpen, setAvatarMenuOpen] = useState(false);
  const avatarRef = useRef(null);
  const router = useRouter();

  useEffect(() => {
    if (!avatarMenuOpen) return undefined;
    const closeIfOutside = (event) => {
      if (avatarRef.current && !avatarRef.current.contains(event.target)) setAvatarMenuOpen(false);
    };
    document.addEventListener('mousedown', closeIfOutside);
    return () => document.removeEventListener('mousedown', closeIfOutside);
  }, [avatarMenuOpen]);

  useEffect(() => {
    const load = async () => {
      try {
        const [profileResponse, resumeResponse] = await Promise.all([
          api.get('/user/profile'),
          api.get('/user/resume'),
        ]);
        setProfile(profileResponse.data);
        setResume(resumeResponse.data);
      } catch (error) {
        setToast({ type: 'error', message: error.response?.data?.message || 'Unable to load settings.' });
      }
    };
    load();
  }, []);

  if (!profile) return <SkeletonLoader rows={4} />;

  const saveProfile = async () => {
    if (!profile.firstName || !profile.lastName) {
      setToast({ type: 'error', message: 'First and last name are required.' });
      return;
    }
    if (profile.linkedIn && !/^https?:\/\/(www\.)?linkedin\.com\/.+/i.test(profile.linkedIn)) {
      setToast({ type: 'error', message: 'Please enter a valid LinkedIn URL.' });
      return;
    }
    setSubmitting(true);
    try {
      const response = await api.put('/user/profile', profile);
      localStorage.setItem('user', JSON.stringify(response.data.user));
      updateUser(response.data.user);
      setProfile(response.data.user);
      setToast({ type: 'success', message: 'Profile saved successfully.' });
    } catch (error) {
      setToast({ type: 'error', message: error.response?.data?.message || 'Unable to save profile.' });
    } finally {
      setSubmitting(false);
    }
  };

  const uploadAvatar = async (file) => {
    if (!file) return;
    const formData = new FormData();
    formData.append('avatar', file);
    try {
      const response = await api.post('/user/avatar', formData, { headers: { 'Content-Type': 'multipart/form-data' } });
      const updatedProfile = { ...profile, avatarUrl: response.data.avatarUrl };
      setProfile(updatedProfile);
      updateUser(updatedProfile);
      setToast({ type: 'success', message: 'Avatar updated.' });
    } catch (error) {
      setToast({ type: 'error', message: error.response?.data?.message || 'Unable to upload avatar.' });
    }
  };

  const removeAvatar = async () => {
    try {
      await api.delete('/user/avatar');
      const updatedProfile = { ...profile, avatarUrl: null };
      setProfile(updatedProfile);
      updateUser(updatedProfile);
      setConfirm(null);
      setToast({ type: 'success', message: 'Avatar removed.' });
    } catch (error) {
      setToast({ type: 'error', message: error.response?.data?.message || 'Unable to remove avatar.' });
    }
  };

  const uploadResume = async (file) => {
    if (!file) return;
    if (!/\.(pdf|docx)$/i.test(file.name) || file.size > 10 * 1024 * 1024) {
      setToast({ type: 'error', message: 'Upload a PDF/DOCX resume under 10MB.' });
      return;
    }
    setUploading(true);
    const formData = new FormData();
    formData.append('resume', file);
    try {
      const response = await api.post('/user/resume', formData, { headers: { 'Content-Type': 'multipart/form-data' } });
      setResume(response.data.resume);
      setToast({ type: 'success', message: 'Resume uploaded successfully.' });
    } catch (error) {
      setToast({ type: 'error', message: error.response?.data?.message || 'Unable to upload resume.' });
    } finally {
      setUploading(false);
    }
  };

  const deleteResume = async () => {
    try {
      await api.delete('/user/resume');
      setResume(null);
      setConfirm(null);
      setToast({ type: 'success', message: 'Resume deleted.' });
    } catch (error) {
      setToast({ type: 'error', message: error.response?.data?.message || 'Unable to delete resume.' });
    }
  };

  const updatePassword = async () => {
    if (passwords.newPassword !== passwords.confirmPassword) {
      setToast({ type: 'error', message: 'New passwords do not match.' });
      return;
    }
    setSubmitting(true);
    try {
      await api.put('/user/password', {
        currentPassword: passwords.currentPassword,
        newPassword: passwords.newPassword,
      });
      setPasswords({ currentPassword: '', newPassword: '', confirmPassword: '' });
      setToast({ type: 'success', message: 'Password updated.' });
    } catch (error) {
      setToast({ type: 'error', message: error.response?.data?.message || 'Unable to update password.' });
    } finally {
      setSubmitting(false);
    }
  };

  const deleteSessions = async () => {
    await api.delete('/user/sessions');
    setConfirm(null);
    setToast({ type: 'success', message: 'All interview sessions deleted.' });
  };

  const deleteAccount = async () => {
    await api.delete('/user/account');
    localStorage.clear();
    router.push('/');
  };

  return (
    <div className="screen-stack">
      <Toast toast={toast} onClose={() => setToast(null)} />
      <nav className="settings-tabs">
        <NavLink to="/settings/profile">Profile</NavLink>
        <NavLink to="/settings/resume">Resume</NavLink>
        <NavLink to="/settings/security">Security</NavLink>
      </nav>

      {tab === 'profile' && (
        <section className="panel settings-panel">
          <div className="avatar-edit" ref={avatarRef}>
            <button
              type="button"
              className="avatar avatar--large avatar-button avatar--editable"
              onClick={() => setAvatarMenuOpen((value) => !value)}
              aria-haspopup="true"
              aria-expanded={avatarMenuOpen}
              aria-label={profile.avatarUrl ? 'Edit avatar' : 'Add avatar'}
            >
              {profile.avatarUrl ? <img src={profile.avatarUrl} alt="Profile avatar" /> : `${profile.firstName?.[0] || 'P'}${profile.lastName?.[0] || 'P'}`}
              <span className="avatar-edit__icon" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 20h9" />
                  <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4Z" />
                </svg>
              </span>
            </button>
            <input id="avatar-input" type="file" accept="image/*" onChange={(event) => { uploadAvatar(event.target.files[0]); setAvatarMenuOpen(false); }} />
            {avatarMenuOpen && (
              <div className="avatar-edit__menu">
                <label htmlFor="avatar-input" className="avatar-edit__option">{profile.avatarUrl ? 'Change photo' : 'Add photo'}</label>
                {profile.avatarUrl && (
                  <button
                    type="button"
                    className="avatar-edit__option avatar-edit__option--danger"
                    onClick={() => { setAvatarMenuOpen(false); setConfirm('avatar'); }}
                  >
                    Remove photo
                  </button>
                )}
              </div>
            )}
          </div>
          <div className="form-grid form-grid--two">
            {[
              ['First Name', 'firstName'],
              ['Last Name', 'lastName'],
              ['Email', 'email'],
              ['Target Job Role', 'targetJobRole'],
              ['LinkedIn Profile URL', 'linkedIn'],
            ].map(([label, key]) => (
              <label className="field" key={key}>
                <span>{label}</span>
                <input
                  value={profile[key] || ''}
                  readOnly={key === 'email'}
                  onChange={(event) => setProfile({ ...profile, [key]: event.target.value })}
                />
              </label>
            ))}
          </div>
          <div className="button-row">
            <button className="gradient-button" disabled={submitting} onClick={saveProfile}>{submitting ? 'Saving...' : 'Save Changes'}</button>
            <button className="secondary-button" onClick={() => window.location.reload()}>Cancel</button>
          </div>
        </section>
      )}

      {tab === 'resume' && (
        <section className="panel settings-panel">
          {resume?.isActive ? (
            <div className="resume-card">
              <div>
                <h3>{resume.fileName}</h3>
                <p>{formatFileSize(resume.fileSize)} - Uploaded {new Date(resume.uploadedAt).toLocaleDateString()}</p>
                <span className="badge badge--success">Active</span>
              </div>
              <div className="button-row">
                <button className="secondary-button" onClick={() => window.open(resume.url || '#', '_blank')}>View</button>
                <label className="secondary-button" htmlFor="resume-input">Replace</label>
                <button className="secondary-button danger-outline" onClick={() => setConfirm('resume')}>Delete</button>
              </div>
            </div>
          ) : (
            <p className="muted">No active resume uploaded yet.</p>
          )}
          <div className="upload-zone">
            <strong>Upload Resume</strong>
            <p>PDF/DOCX, max 10MB.</p>
            <input id="resume-input" type="file" accept=".pdf,.docx" onChange={(event) => uploadResume(event.target.files[0])} />
            <label htmlFor="resume-input" className="secondary-button">{uploading ? 'Uploading...' : 'Browse Resume'}</label>
            {uploading && <div className="upload-progress"><span /></div>}
          </div>
        </section>
      )}

      {tab === 'security' && (
        <section className="screen-stack">
          <article className="panel settings-panel">
            <h3>Change Password</h3>
            <div className="form-grid form-grid--two">
              {[
                ['Current Password', 'currentPassword'],
                ['New Password', 'newPassword'],
                ['Confirm New Password', 'confirmPassword'],
              ].map(([label, key]) => (
                <label className="field" key={key}>
                  <span>{label}</span>
                  <input
                    type="password"
                    value={passwords[key]}
                    onChange={(event) => setPasswords({ ...passwords, [key]: event.target.value })}
                  />
                </label>
              ))}
            </div>
            <p className="muted">Strength: {strength(passwords.newPassword)} - Match: {passwords.newPassword && passwords.newPassword === passwords.confirmPassword ? 'yes' : 'no'}</p>
            <button className="gradient-button" disabled={submitting} onClick={updatePassword}>Update Password</button>
          </article>

          <article className="panel danger-zone">
            <h3>Danger Zone</h3>
            <p>These actions are permanent and cannot be undone.</p>
            <div className="button-row">
              <button className="secondary-button danger-outline" onClick={() => setConfirm('sessions')}>Delete All Sessions</button>
              <button className="secondary-button danger-outline" onClick={() => setConfirm('account')}>Delete Account</button>
            </div>
          </article>
        </section>
      )}

      {confirm && (
        <div className="modal-backdrop">
          <div className="modal-card">
            <h3>Confirm action</h3>
            <p>{confirm === 'account' ? 'Type DELETE mentally, then confirm to permanently delete your account.' : 'This will remove the selected data.'}</p>
            <div className="button-row">
              <button className="secondary-button" onClick={() => setConfirm(null)}>Cancel</button>
              <button
                className="gradient-button danger-gradient"
                onClick={confirm === 'resume' ? deleteResume : confirm === 'avatar' ? removeAvatar : confirm === 'sessions' ? deleteSessions : deleteAccount}
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default Settings;
