'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useAuth } from '../context/AuthContext';

const categories = [
  'Software Engineer',
  'Data Analyst',
  'Product Manager',
  'Cybersecurity',
  'HR Interview',
  'Fresh Graduate',
];

const stats = [
  { value: '2', label: 'practice modes' },
  { value: '10+', label: 'signals tracked' },
  { value: '3 min', label: 'to begin' },
  { value: '0', label: 'cost to start' },
];

const steps = [
  {
    number: '1',
    title: 'Create your interview goal',
    desc: 'Tell PrepPilot the role you are aiming for and the kind of interview you want to practice.',
  },
  {
    number: '2',
    title: 'Practice with guided tools',
    desc: 'Use tutor mode for coaching or mock mode when you want a realistic timed session.',
  },
  {
    number: '3',
    title: 'Review your readiness',
    desc: 'See confidence, pace, structure, eye contact, and answer quality in one readable report.',
  },
];

const features = [
  {
    kicker: 'Question builder',
    title: 'Role-aware interview questions',
    desc: 'Generate questions for your target role, seniority, and focus area so practice feels specific from the first session.',
  },
  {
    kicker: 'Live coaching',
    title: 'Tutor mode that guides gently',
    desc: 'Receive real-time prompts for clarity, pace, posture, filler words, and answer structure while you practice.',
  },
  {
    kicker: 'Simulation',
    title: 'Mock mode for interview pressure',
    desc: 'Practice with timers and follow-up questions, then review your report after the full simulation is complete.',
  },
  {
    kicker: 'Analytics',
    title: 'Readable performance reports',
    desc: 'Turn speech, emotion, and answer-quality signals into practical next steps instead of scattered metrics.',
  },
];

const prepPaths = [
  {
    label: 'Behavioral',
    title: 'Tell stronger stories',
    raised: '72%',
    goal: '90% readiness',
    desc: 'Practice STAR answers, confidence, and clarity.',
    image: 'https://images.unsplash.com/photo-1556761175-b413da4baf72?auto=format&fit=crop&w=900&q=80',
  },
  {
    label: 'Technical',
    title: 'Explain complex work simply',
    raised: '64%',
    goal: '85% readiness',
    desc: 'Work through role-specific follow-ups and concise explanations.',
    image: 'https://images.unsplash.com/photo-1552664730-d307ca884978?auto=format&fit=crop&w=900&q=80',
  },
  {
    label: 'Final round',
    title: 'Build calm under pressure',
    raised: '81%',
    goal: '95% readiness',
    desc: 'Run timed mock sessions and track composure.',
    image: 'https://images.unsplash.com/photo-1517245386807-bb43f82c33c4?auto=format&fit=crop&w=900&q=80',
  },
];

const LandingPage = () => {
  const { isAuthenticated } = useAuth();
  const router = useRouter();
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const handleScroll = () => setScrolled(window.scrollY > 24);
    window.addEventListener('scroll', handleScroll);
    handleScroll();
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  const primaryCta = isAuthenticated ? (
    <button className="btn btn--primary" onClick={() => router.push('/dashboard')}>
      Open dashboard
    </button>
  ) : (
    <Link href="/register" className="btn btn--primary">
      Start practicing
    </Link>
  );

  return (
    <div className="landing">
      <nav className={`site-nav ${scrolled ? 'site-nav--scrolled' : ''}`}>
        <div className="site-nav__inner">
          <Link href="/" className="brand">
            <span className="brand__mark">P</span>
            <span className="brand__name">PrepPilot</span>
          </Link>

          <div className="site-nav__links" aria-label="Main navigation">
            <a href="#features">Features</a>
            <a href="#how-it-works">How it works</a>
            <a href="#practice-paths">Practice paths</a>
          </div>

          <div className="site-nav__actions">
            {isAuthenticated ? (
              <button className="nav-link-button" onClick={() => router.push('/dashboard')}>
                Dashboard
              </button>
            ) : (
              <Link href="/login" className="nav-link-button">
                Sign in
              </Link>
            )}
            {primaryCta}
          </div>
        </div>
      </nav>

      <header className="hero">
        <img
          className="hero__image"
          src="/images/hero-session.svg"
          alt="PrepPilot's live interview session screen, showing eye-contact feedback, speaking pace, a live mic waveform, and call controls"
          loading="eager"
          fetchPriority="high"
        />
        <div className="hero__overlay" />
        <div className="hero__content">
          <p className="eyebrow">AI interview preparation platform</p>
          <h1>PrepPilot</h1>
          <p className="hero__lead">
            Build interview confidence with guided practice, realistic mock sessions,
            and performance reports that make your next step clear.
          </p>
          <div className="hero__actions">
            {primaryCta}
            <Link href="/login" className="btn btn--secondary">
              Sign in
            </Link>
          </div>
          <div className="hero__assurance" aria-label="Trust points">
            <span>No credit card required</span>
            <span>Personalized questions</span>
            <span>Readable feedback</span>
          </div>
        </div>

        <div className="hero__chips" aria-label="Popular practice categories">
          {categories.map((category) => (
            <a key={category} href="#practice-paths" className="category-chip">
              {category}
            </a>
          ))}
        </div>
      </header>

      <main>
        <section className="stats-band" aria-label="PrepPilot highlights">
          <div className="stats-band__inner">
            {stats.map((stat) => (
              <div className="stat" key={stat.label}>
                <strong>{stat.value}</strong>
                <span>{stat.label}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="section section--intro" id="how-it-works">
          <div className="section__heading">
            <p className="eyebrow">Easy, powerful, trusted</p>
            <h2>Interview practice that feels organized from the start</h2>
            <p>
              Inspired by the simplicity of fundraising flows, PrepPilot helps you create
              a goal, practice with support, and see progress without digging through noise.
            </p>
          </div>

          <div className="steps-grid">
            {steps.map((step) => (
              <article className="step-card" key={step.number}>
                <span>{step.number}</span>
                <h3>{step.title}</h3>
                <p>{step.desc}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="section" id="practice-paths">
          <div className="section__heading section__heading--split">
            <div>
              <p className="eyebrow">Discover what to improve</p>
              <h2>Practice paths for the interviews you care about</h2>
            </div>
            <p>
              Each path works like a readiness campaign: define the goal, practice,
              and watch your strongest signals move forward.
            </p>
          </div>

          <div className="fundraiser-grid">
            {prepPaths.map((path) => (
              <article className="path-card" key={path.title}>
                <div className="path-card__media">
                  <img className="path-card__image" src={path.image} alt="" loading="lazy" decoding="async" />
                  <span>{path.label}</span>
                </div>
                <div className="path-card__body">
                  <h3>{path.title}</h3>
                  <p>{path.desc}</p>
                  <div className="progress">
                    <div className="progress__track">
                      <span style={{ width: path.raised }} />
                    </div>
                    <div className="progress__meta">
                      <strong>{path.raised} ready</strong>
                      <span>{path.goal}</span>
                    </div>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="section section--soft" id="features">
          <div className="section__heading">
            <p className="eyebrow">What you get</p>
            <h2>Tools that help you prepare with purpose</h2>
          </div>

          <div className="feature-list">
            {features.map((feature) => (
              <article className="feature-row" key={feature.title}>
                <span>{feature.kicker}</span>
                <div>
                  <h3>{feature.title}</h3>
                  <p>{feature.desc}</p>
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="section mode-section">
          <div className="mode-copy">
            <p className="eyebrow">Two ways to practice</p>
            <h2>Choose coaching when you are learning, simulation when you are ready.</h2>
            <p>
              PrepPilot keeps both experiences clear so your practice always matches
              your current confidence level.
            </p>
            {primaryCta}
          </div>

          <div className="mode-grid">
            <article className="mode-card">
              <span>Tutor mode</span>
              <h3>Guided practice</h3>
              <p>Real-time coaching for voice pace, clarity, posture, and answer structure.</p>
              <ul>
                <li>Live prompts</li>
                <li>Supportive coaching</li>
                <li>Confidence tracking</li>
              </ul>
            </article>
            <article className="mode-card">
              <span>Mock mode</span>
              <h3>Interview simulation</h3>
              <p>Timed questions, realistic pressure, and a detailed report after the session.</p>
              <ul>
                <li>Strict timers</li>
                <li>Follow-up questions</li>
                <li>Post-session insights</li>
              </ul>
            </article>
          </div>
        </section>

        <section className="cta-strip">
          <div>
            <p className="eyebrow">Start today</p>
            <h2>Get ready for the interview that matters next.</h2>
          </div>
          <div className="cta-strip__actions">
            {primaryCta}
            {!isAuthenticated && (
              <Link href="/login" className="btn btn--text">
                I already have an account
              </Link>
            )}
          </div>
        </section>
      </main>

      <footer className="footer">
        <div className="footer__inner">
          <Link href="/" className="brand">
            <span className="brand__mark">P</span>
            <span className="brand__name">PrepPilot</span>
          </Link>
          <p>AI-powered interview preparation for confident candidates.</p>
          <div className="footer__links">
            <a href="#features">Features</a>
            <a href="#how-it-works">How it works</a>
            <Link href="/login">Sign in</Link>
            <Link href="/register">Create account</Link>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default LandingPage;
