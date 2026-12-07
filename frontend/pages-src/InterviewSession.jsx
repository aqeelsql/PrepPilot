'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import api from '../config/api';
import SkeletonLoader from '../components/SkeletonLoader';
import Toast from '../components/Toast';
import { VisionSessionTracker } from './lib/vision/visionSessionTracker';

const MAX_LIVE_FEEDBACK_ITEMS = 4;
const FINAL_VISION_FLUSH_TIMEOUT_MS = 2000;

const EXPRESSION_LABELS = { neutral: 'Neutral', confident: 'Confident', nervous: 'Nervous', stressed: 'Stressed' };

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
    const stored = sessionStorage.getItem(audioCacheKey(sessionId, questionId));
    return stored ? JSON.parse(stored) : null;
  } catch {
    sessionStorage.removeItem(audioCacheKey(sessionId, questionId));
    return null;
  }
};

const setCachedQuestionAudio = (sessionId, questionId, audioBase64, mimeType = 'audio/wav') => {
  try {
    sessionStorage.setItem(audioCacheKey(sessionId, questionId), JSON.stringify({ audioBase64, mimeType }));
  } catch {
    sessionStorage.removeItem(audioCacheKey(sessionId, questionId));
  }
};

const getLiveTranscriptSocketUrl = (sessionId) => {
  const token = localStorage.getItem('token') || localStorage.getItem('prepPilot_token') || '';
  const configuredApiUrl = process.env.NEXT_PUBLIC_API_URL;
  // WebSocket() requires an absolute URL — it throws SyntaxError on a
  // relative one. NEXT_PUBLIC_API_URL is commonly a relative path (e.g.
  // "/api", used for the Next.js rewrite proxy to REST calls), so it can
  // only be used here when it's actually absolute; otherwise fall back to
  // building an absolute origin from the current page.
  const isAbsoluteApiUrl = /^https?:\/\//i.test(configuredApiUrl || '');
  const apiOrigin = isAbsoluteApiUrl
    ? configuredApiUrl.replace(/\/api\/?$/, '')
    : process.env.NODE_ENV === 'development'
    ? `${window.location.protocol}//${window.location.hostname}:5001`
    : window.location.origin;
  const base = `${apiOrigin.replace(/^http/, 'ws')}/api`;

  const params = new URLSearchParams({
    token,
    sessionId: sessionId || '',
  });
  return `${base}/interview/live-transcript?${params.toString()}`;
};

const LIVE_TRANSCRIPT_SAMPLE_RATE = 16000;
const LIVE_TRANSCRIPT_FRAME_MS = 10;
const SCRIPT_PROCESSOR_BUFFER_SIZE = 256;
const MAX_PENDING_PCM_CHUNKS = Math.ceil(10000 / LIVE_TRANSCRIPT_FRAME_MS);
const AUDIO_WORKLET_VERSION = 'stt-realtime-10ms-v2';
// Hard cap on how long "stop recording" waits for Deepgram's trailing final
// transcript before giving up and proceeding with whatever's accumulated so
// far — only actually incurred now when there's genuinely unflushed interim
// speech (see finalizeLiveTranscript's early-exit), so this can stay short:
// 400ms comfortably covers the typical sub-200ms round trip for a real
// pending finalize without adding a noticeable pause when it does fire.
const FINALIZE_WAIT_MS = 400;

// `true`/`false` as a build-time env var overrides these getUserMedia audio
// constraints; current values (all on) are the default, unchanged. Useful
// for A/B testing accuracy with noise suppression / AGC off — see README.
const envFlag = (value, fallback) => (value === undefined || value === '' ? fallback : value !== 'false');
const STT_ECHO_CANCELLATION = envFlag(process.env.NEXT_PUBLIC_STT_ECHO_CANCELLATION, true);
const STT_NOISE_SUPPRESSION = envFlag(process.env.NEXT_PUBLIC_STT_NOISE_SUPPRESSION, true);
const STT_AUTO_GAIN_CONTROL = envFlag(process.env.NEXT_PUBLIC_STT_AUTO_GAIN_CONTROL, true);

const mergeTranscriptSegment = (current, segment) => {
  const base = (current || '').replace(/\s+/g, ' ').trim();
  const next = (segment || '').replace(/\s+/g, ' ').trim();
  if (!next) return base;
  if (!base) return next;

  const baseLower = base.toLowerCase();
  const nextLower = next.toLowerCase();
  if (baseLower.endsWith(nextLower)) return base;
  if (nextLower.startsWith(baseLower)) return next;

  return `${base} ${next}`.replace(/\s+/g, ' ').trim();
};

const resampleBuffer = (buffer, inputSampleRate, outputSampleRate = LIVE_TRANSCRIPT_SAMPLE_RATE) => {
  if (!buffer?.length) return new Float32Array();
  if (!inputSampleRate || outputSampleRate === inputSampleRate) return buffer.slice(0);

  const ratio = inputSampleRate / outputSampleRate;
  const outputLength = Math.max(1, Math.round(buffer.length / ratio));
  const result = new Float32Array(outputLength);

  if (ratio < 1) {
    for (let outputOffset = 0; outputOffset < outputLength; outputOffset += 1) {
      const inputIndex = outputOffset * ratio;
      const before = Math.floor(inputIndex);
      const after = Math.min(before + 1, buffer.length - 1);
      const weight = inputIndex - before;
      result[outputOffset] = buffer[before] + (buffer[after] - buffer[before]) * weight;
    }
    return result;
  }

  let inputOffset = 0;

  for (let outputOffset = 0; outputOffset < outputLength; outputOffset += 1) {
    const nextInputOffset = Math.round((outputOffset + 1) * ratio);
    let accumulator = 0;
    let count = 0;

    for (let i = inputOffset; i < nextInputOffset && i < buffer.length; i += 1) {
      accumulator += buffer[i];
      count += 1;
    }

    result[outputOffset] = count ? accumulator / count : 0;
    inputOffset = nextInputOffset;
  }

  return result;
};

const floatTo16BitPCM = (floatBuffer) => {
  const pcm = new Int16Array(floatBuffer.length);

  for (let i = 0; i < floatBuffer.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, floatBuffer[i]));
    pcm[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
  }

  return pcm.buffer;
};

const InterviewSession = () => {
  const params = useSearchParams();
  const mode = params.get('mode') || sessionStorage.getItem('mode') || 'tutor';
  const storedFirstQuestion = useMemo(() => getStoredFirstQuestion(), []);
  const [questions, setQuestions] = useState(() => (storedFirstQuestion ? [storedFirstQuestion] : []));
  const [totalQuestions, setTotalQuestions] = useState(() => Number(sessionStorage.getItem('totalQuestions')) || 8);
  const [index, setIndex] = useState(0);
  const [answerText, setAnswerText] = useState('');
  const [liveTranscript, setLiveTranscript] = useState('');
  const [interimText, setInterimText] = useState('');
  const [lastTranscript, setLastTranscript] = useState(null);
  const [elapsed, setElapsed] = useState(0);
  const [countdown, setCountdown] = useState(90);
  const [loading, setLoading] = useState(!storedFirstQuestion);
  const [submitting, setSubmitting] = useState(false);
  const [toast, setToast] = useState(null);
  // Real live coaching (tutor mode only): speech nudges from
  // voice.live_tracker plus eye-contact/posture nudges from
  // VisionSessionTracker, merged into one feed — see camera-feedback-overlay
  // in the render below.
  const [liveFeedback, setLiveFeedback] = useState([]);
  // Continuous per-frame readout (expression/smiling/eye-contact/posture),
  // updated every ~400ms — separate from liveFeedback's rare sustained
  // nudges, so the panel always shows the current read instead of sitting
  // empty between nudge events.
  const [visionStatus, setVisionStatus] = useState(null);
  const [fillerWordCount, setFillerWordCount] = useState(0);
  const [liveWpm, setLiveWpm] = useState(null);
  const recordingStartedAtRef = useRef(null);
  // Per-answer timing sent with the submission (browser clock): when the
  // question audio finished and when/for how long this answer was recorded.
  // Feeds response latency and the WPM fallback in the backend scoring.
  const questionEndedAtRef = useRef(null);
  const answerTimingRef = useRef(null);

  const [isAiSpeaking, setIsAiSpeaking] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [isLiveTranscriptConnected, setIsLiveTranscriptConnected] = useState(false);

  const mediaRecorderRef = useRef(null);
  const audioChunksRef = useRef([]);
  const partialChunksRef = useRef([]);
  const partialHeaderRef = useRef(null);
  const audioBlobRef = useRef(null);
  const aiAudioRef = useRef(null);
  const ttsAbortRef = useRef(null);
  const liveSocketRef = useRef(null);
  const liveSocketReadyRef = useRef(false);
  const liveSocketPromiseRef = useRef(null);
  const liveFinalTranscriptRef = useRef('');
  const liveInterimTranscriptRef = useRef('');
  const liveTranscriptRef = useRef('');
  const interimTextRef = useRef('');
  const prefetchedNextRef = useRef(new Set());
  const askedQuestionIdsRef = useRef(new Set());
  const speechRequestRef = useRef(0);
  const lastAutoSpokenQuestionRef = useRef('');
  const mountedRef = useRef(true);
  const streamRef = useRef(null);
  const audioContextRef = useRef(null);
  const audioSourceRef = useRef(null);
  const audioProcessorRef = useRef(null);
  const silentGainRef = useRef(null);
  const startRecordingRef = useRef(null);
  const partialIntervalRef = useRef(null);
  const recordingMimeRef = useRef('audio/webm');
  const pendingPcmRef = useRef([]);
  const lastDeepgramLiveAtRef = useRef(0);
  const videoRef = useRef(null);
  const visionTrackerRef = useRef(null);

  const router = useRouter();
  const sessionId = sessionStorage.getItem('sessionId');
  const currentQuestion = questions[index];
  const isTutor = mode === 'tutor';
  const [voiceStarted, setVoiceStarted] = useState(false);

  const stopAllSpeech = useCallback((updateState = true) => {
    speechRequestRef.current += 1;
    if (ttsAbortRef.current) {
      ttsAbortRef.current.abort();
      ttsAbortRef.current = null;
    }
    if (aiAudioRef.current) {
      aiAudioRef.current.pause();
      aiAudioRef.current.src = '';
      aiAudioRef.current = null;
    }
    if (updateState && mountedRef.current) {
      setIsAiSpeaking(false);
    }
  }, []);

  const playQuestionAudio = useCallback(async (question, options = {}) => {
    const questionId = question?.questionId;
    if (!sessionId || !questionId) return;

    stopAllSpeech();
    const requestId = speechRequestRef.current + 1;
    speechRequestRef.current = requestId;
    const autoRecordAfter = Boolean(options.autoRecordAfter);

    const playBase64Audio = async (audioBase64, mimeType = 'audio/wav') => {
      if (!audioBase64 || speechRequestRef.current !== requestId || !mountedRef.current) return false;
      const audio = new Audio(`data:${mimeType};base64,${audioBase64}`);
      aiAudioRef.current = audio;
      setIsAiSpeaking(true);
      audio.onended = () => {
        if (speechRequestRef.current === requestId && mountedRef.current) {
          setIsAiSpeaking(false);
          if (autoRecordAfter) {
            // Only the automatic first play counts: a manual replay during
            // the answer must not move the latency start point.
            questionEndedAtRef.current = Date.now();
            window.setTimeout(() => {
              startRecordingRef.current?.({ automatic: true });
            }, 350);
          }
        }
      };
      audio.onerror = () => {
        if (speechRequestRef.current === requestId && mountedRef.current) {
          setIsAiSpeaking(false);
          setToast({ type: 'error', message: 'Unable to play Deepgram question audio.' });
        }
      };
      try {
        await audio.play();
        return true;
      } catch {
        if (aiAudioRef.current === audio) {
          aiAudioRef.current.pause();
          aiAudioRef.current.src = '';
          aiAudioRef.current = null;
        }
        if (speechRequestRef.current === requestId && mountedRef.current) {
          setIsAiSpeaking(false);
          setToast({ type: 'error', message: 'Browser blocked audio playback. Click Replay Question to play Deepgram audio.' });
        }
        return false;
      }
    };

    const cachedAudio = getCachedQuestionAudio(sessionId, questionId);
    if (cachedAudio?.audioBase64 && await playBase64Audio(cachedAudio.audioBase64, cachedAudio.mimeType)) return;

    const controller = new AbortController();
    ttsAbortRef.current = controller;
    try {
      setIsAiSpeaking(true);
      const response = await api.get(`/interview/${sessionId}/questions/${questionId}/audio`, {
        signal: controller.signal,
        timeout: 45000,
      });
      if (ttsAbortRef.current === controller) ttsAbortRef.current = null;
      const audioBase64 = response.data.audioBase64 || response.data.audio_base64;
      const mimeType = response.data.mimeType || 'audio/wav';
      if (!audioBase64) {
        throw new Error('Deepgram did not return audio.');
      }
      setCachedQuestionAudio(sessionId, questionId, audioBase64, mimeType);
      await playBase64Audio(audioBase64, mimeType);
    } catch (error) {
      if (error.code !== 'ERR_CANCELED' && error.name !== 'CanceledError' && mountedRef.current) {
        setIsAiSpeaking(false);
        setToast({ type: 'error', message: error.response?.data?.message || error.message || 'Unable to generate Deepgram audio.' });
      }
    }
  }, [sessionId, stopAllSpeech]);

  const prefetchNextQuestion = useCallback(async (question) => {
    if (!sessionId || !question?.questionId) return;
    const currentOrder = Number(question.order || index + 1);
    if (!currentOrder || currentOrder >= totalQuestions) return;

    const prefetchKey = `${sessionId}:${currentOrder}`;
    if (prefetchedNextRef.current.has(prefetchKey)) return;
    prefetchedNextRef.current.add(prefetchKey);

    try {
      const response = await api.post(`/interview/${sessionId}/questions/prefetch`, {
        currentOrder,
        questionId: question.questionId,
      });
      const nextQuestion = response.data.nextQuestion;
      if (!nextQuestion?.questionId) return;

      setQuestions((current) => {
        const exists = current.some((item) => item.questionId === nextQuestion.questionId);
        return exists ? current : [...current, nextQuestion].sort((a, b) => Number(a.order || 0) - Number(b.order || 0));
      });

      if (!getCachedQuestionAudio(sessionId, nextQuestion.questionId)) {
        const audioResponse = await api.get(`/interview/${sessionId}/questions/${nextQuestion.questionId}/audio`, {
          timeout: 45000,
        });
        const audioBase64 = audioResponse.data.audioBase64 || audioResponse.data.audio_base64;
        if (audioBase64) {
          setCachedQuestionAudio(sessionId, nextQuestion.questionId, audioBase64, audioResponse.data.mimeType || 'audio/wav');
        }
      }
    } catch {
      prefetchedNextRef.current.delete(prefetchKey);
    }
  }, [index, sessionId, totalQuestions]);

  // Asks the backend to force Deepgram to finalize whatever audio it has
  // buffered right now (the last second or so of speech, which Deepgram's
  // own endpointing silence-wait usually hasn't finalized yet the instant
  // recording stops) and waits — capped at FINALIZE_WAIT_MS — for the
  // "finalized" ack before the caller is allowed to close the socket and
  // read the accumulated transcript. A no-op (resolves immediately) if the
  // live socket was never connected, so it never blocks the fallback path.
  //
  // Also a no-op whenever there's no outstanding interim text: if the
  // speaker paused before stopping, Deepgram has *already* finalized
  // everything on its own (normal endpointing) — there's nothing left to
  // finalize, so Deepgram sends no response to a Finalize request in that
  // case, and waiting here would just burn the full timeout on every single
  // answer for no benefit. Only worth asking (and waiting) when there's
  // genuinely unflushed speech at risk of being lost.
  const finalizeLiveTranscript = useCallback(
    () =>
      new Promise((resolve) => {
        const socket = liveSocketRef.current;
        if (
          !socket ||
          socket.readyState !== WebSocket.OPEN ||
          !liveSocketReadyRef.current ||
          !liveInterimTranscriptRef.current.trim()
        ) {
          resolve();
          return;
        }

        let settled = false;
        const finish = () => {
          if (settled) return;
          settled = true;
          socket.removeEventListener('message', onMessage);
          window.clearTimeout(timer);
          resolve();
        };

        const onMessage = (event) => {
          try {
            if (JSON.parse(event.data).type === 'finalized') finish();
          } catch {
            // Not JSON, or not the message we're waiting for — ignore;
            // the main socket.onmessage handler still processes it normally.
          }
        };

        socket.addEventListener('message', onMessage);
        const timer = window.setTimeout(finish, FINALIZE_WAIT_MS);
        try {
          socket.send(JSON.stringify({ type: 'finalize' }));
        } catch {
          finish();
        }
      }),
    []
  );

  const closeLiveTranscriptSocket = useCallback(() => {
    const socket = liveSocketRef.current;
    liveSocketRef.current = null;
    liveSocketReadyRef.current = false;
    liveSocketPromiseRef.current = null;
    setIsLiveTranscriptConnected(false);

    if (socket && socket.readyState === WebSocket.OPEN) {
      try {
        socket.send(JSON.stringify({ type: 'CloseStream' }));
      } catch {}
      try {
        socket.close();
      } catch {}
    }
  }, []);

  const openLiveTranscriptSocket = useCallback(() => {
    const existingSocket = liveSocketRef.current;
    if (existingSocket?.readyState === WebSocket.OPEN && liveSocketReadyRef.current) {
      return Promise.resolve(existingSocket);
    }
    if (
      liveSocketPromiseRef.current &&
      existingSocket &&
      [WebSocket.CONNECTING, WebSocket.OPEN].includes(existingSocket.readyState)
    ) {
      return liveSocketPromiseRef.current;
    }

    return liveSocketPromiseRef.current = new Promise((resolve, reject) => {
      if (!sessionId) {
        reject(new Error('Missing interview session.'));
        return;
      }

      closeLiveTranscriptSocket();
      liveFinalTranscriptRef.current = '';
      liveInterimTranscriptRef.current = '';

      const socket = new WebSocket(getLiveTranscriptSocketUrl(sessionId));
      liveSocketRef.current = socket;
      liveSocketReadyRef.current = false;
      let settled = false;

      const fail = (message) => {
        if (!settled) {
          settled = true;
          liveSocketReadyRef.current = false;
          liveSocketPromiseRef.current = null;
          reject(new Error(message));
        }
      };

      const readyTimer = window.setTimeout(() => {
        if (socket.readyState === WebSocket.OPEN) {
          try {
            socket.close();
          } catch {}
        }
        fail('Live transcript did not become ready yet. Recording will continue and final transcription will run on submit.');
      }, 10000);

      const updateTranscript = () => {
        liveTranscriptRef.current = liveFinalTranscriptRef.current.trim();
        interimTextRef.current = liveInterimTranscriptRef.current.trim();
        setLiveTranscript(liveTranscriptRef.current);
        setInterimText(interimTextRef.current);
      };

      socket.onopen = () => {
        setIsLiveTranscriptConnected(false);
      };

      socket.onmessage = (event) => {
        let payload;
        try {
          payload = JSON.parse(event.data);
        } catch {
          return;
        }

        if (payload.type === 'ready') {
          window.clearTimeout(readyTimer);
          liveSocketReadyRef.current = true;
          liveSocketPromiseRef.current = null;
          setIsLiveTranscriptConnected(true);
          if (!settled) {
            settled = true;
            resolve(socket);
          }
          return;
        }

        if (payload.type === 'error') {
          const message = payload.message || 'Live transcription failed.';
          window.clearTimeout(readyTimer);
          setToast({ type: 'error', message });
          fail(message);
          return;
        }

        // Endpoint events are timing signals only. Keep interim text visible
        // until Deepgram sends an is_final segment.
        if (payload.type === 'utterance_end') {
          return;
        }

        // Real-time coaching nudges from voice.live_tracker (tutor mode
        // only — the backend never emits these in mock mode).
        if (payload.type === 'live_feedback') {
          const item = { id: `${Date.now()}-${Math.random()}`, issue: payload.issue, detail: payload.detail };
          setLiveFeedback((current) => [item, ...current].slice(0, MAX_LIVE_FEEDBACK_ITEMS));
          if (payload.issue === 'filler_word') {
            setFillerWordCount((count) => count + 1);
          }
          return;
        }

        if (payload.type !== 'transcript' || !payload.transcript) return;

        lastDeepgramLiveAtRef.current = Date.now();
        const isFinalSegment = Boolean(payload.isFinal || payload.speechFinal);
        if (isFinalSegment) {
          liveFinalTranscriptRef.current = mergeTranscriptSegment(liveFinalTranscriptRef.current, payload.transcript);
          liveInterimTranscriptRef.current = '';
        } else {
          liveInterimTranscriptRef.current = payload.transcript;
        }
        updateTranscript();
      };

      socket.onerror = () => {
        window.clearTimeout(readyTimer);
        liveSocketReadyRef.current = false;
        liveSocketPromiseRef.current = null;
        setIsLiveTranscriptConnected(false);
        fail('Unable to connect live Deepgram transcription socket. Make sure Flask is running on the same host at port 5001.');
      };

      socket.onclose = (event) => {
        window.clearTimeout(readyTimer);
        liveSocketReadyRef.current = false;
        liveSocketPromiseRef.current = null;
        setIsLiveTranscriptConnected(false);
        if (liveSocketRef.current === socket) {
          liveSocketRef.current = null;
        }
        if (!settled) {
          fail(event.reason || `Live transcription socket closed before Deepgram was ready. Code: ${event.code}`);
        }
      };
    });
  }, [closeLiveTranscriptSocket, sessionId]);

  const stopLivePcmStream = useCallback(() => {
    pendingPcmRef.current = [];

    if (audioProcessorRef.current) {
      // AudioWorkletNode uses .port; ScriptProcessorNode uses .onaudioprocess
      if (audioProcessorRef.current.port) {
        audioProcessorRef.current.port.onmessage = null;
      } else {
        audioProcessorRef.current.onaudioprocess = null;
      }
      try { audioProcessorRef.current.disconnect(); } catch {}
      audioProcessorRef.current = null;
    }

    if (silentGainRef.current) {
      try { silentGainRef.current.disconnect(); } catch {}
      silentGainRef.current = null;
    }

    if (audioSourceRef.current) {
      try { audioSourceRef.current.disconnect(); } catch {}
      audioSourceRef.current = null;
    }

    if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
      audioContextRef.current.close().catch(() => {});
    }
    audioContextRef.current = null;
  }, []);

  const startLivePcmStream = useCallback(async (stream) => {
    stopLivePcmStream();

    const AudioContextConstructor = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextConstructor) {
      throw new Error('This browser does not support low-latency audio streaming.');
    }

    // 16 kHz natively: browser's resampler handles hardware to 16 kHz.
    let audioContext;
    try {
      audioContext = new AudioContextConstructor({
        sampleRate: LIVE_TRANSCRIPT_SAMPLE_RATE,
        latencyHint: 'interactive',
      });
    } catch {
      try {
        audioContext = new AudioContextConstructor({ latencyHint: 'interactive' });
      } catch {
        audioContext = new AudioContextConstructor();
      }
    }
    if (audioContext.state === 'suspended') await audioContext.resume();

    const source = audioContext.createMediaStreamSource(stream);
    const silentGain = audioContext.createGain();
    silentGain.gain.value = 0;

    // onChunk: convert samples to 16-bit mono PCM and send 2-50 ms frames to Deepgram.
    // While the WebSocket isn't open yet, buffer chunks (~10 s at 10 ms) so the
    // first words spoken before the socket handshake completes are not lost.
    const onChunk = (samples) => {
      const pcm = floatTo16BitPCM(resampleBuffer(samples, audioContext.sampleRate));
      const socket = liveSocketRef.current;
      if (!socket || socket.readyState !== WebSocket.OPEN) {
        if (pendingPcmRef.current.length < MAX_PENDING_PCM_CHUNKS) pendingPcmRef.current.push(pcm);
        return;
      }
      const pending = pendingPcmRef.current.splice(0);
      for (const chunk of pending) {
        try { socket.send(chunk); } catch { closeLiveTranscriptSocket(); return; }
      }
      try { socket.send(pcm); } catch { closeLiveTranscriptSocket(); }
    };

    let audioNode;
    let usedWorklet = false;

    // Prefer AudioWorklet. It runs in a dedicated audio thread.
    if (audioContext.audioWorklet) {
      try {
        const workletUrl = `${process.env.PUBLIC_URL || ''}/audio-processor.worklet.js?v=${AUDIO_WORKLET_VERSION}`;
        await audioContext.audioWorklet.addModule(workletUrl);
        const workletNode = new AudioWorkletNode(audioContext, 'pcm-processor');
        workletNode.port.onmessage = (e) => onChunk(new Float32Array(e.data.samples));
        source.connect(workletNode);
        workletNode.connect(silentGain);
        silentGain.connect(audioContext.destination);
        audioNode = workletNode;
        usedWorklet = true;
      } catch (e) {
        console.warn('[PCM] AudioWorklet load failed, falling back to ScriptProcessor:', e.message);
      }
    }

    if (!usedWorklet) {
      // ScriptProcessor fallback uses a 256-sample buffer: 16 ms at 16 kHz.
      const processor = audioContext.createScriptProcessor(SCRIPT_PROCESSOR_BUFFER_SIZE, 1, 1);
      processor.onaudioprocess = (e) => onChunk(e.inputBuffer.getChannelData(0));
      source.connect(processor);
      processor.connect(silentGain);
      silentGain.connect(audioContext.destination);
      audioNode = processor;
    }

    audioContextRef.current = audioContext;
    audioSourceRef.current = source;
    audioProcessorRef.current = audioNode;
    silentGainRef.current = silentGain;
  }, [closeLiveTranscriptSocket, stopLivePcmStream]);

  // Full end-of-interview teardown: releases the camera/mic hardware
  // (stopping every track) and the vision tracker/preview together. Camera
  // and mic now stay live across the whole interview (see
  // ensureMediaStream), so this only runs at endInterview()/unmount — never
  // between individual questions.
  // Returns a promise for the tracker's final summary POST; endInterview()
  // waits on it (capped) so the last window is scored, other callers ignore it.
  const stopVisionTracking = useCallback(() => {
    let finalFlush = Promise.resolve();
    if (visionTrackerRef.current) {
      finalFlush = visionTrackerRef.current.stop();
      visionTrackerRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    setVisionStatus(null);
    return finalFlush;
  }, []);

  // Vision nudges (gaze-away / posture-drift) render in the same "Live
  // Coaching" panel as the speech live_feedback items, tutor mode only —
  // the tracker itself always computes and accumulates regardless of mode
  // (see visionSessionTracker.js), this callback just gates the UI.
  const startVisionTracking = useCallback((stream) => {
    if (!videoRef.current) return;
    if (stream.getVideoTracks().length === 0) {
      console.warn('[Vision] getUserMedia returned no video track — camera preview/tracking will stay off for this recording.');
      return;
    }
    const video = videoRef.current;
    // Setting the `muted` JSX attribute doesn't reliably flip the DOM
    // property in time for autoplay policies to allow play() — set it
    // imperatively first (same reason <audio autoPlay muted> often silently
    // fails to play in React without this).
    video.muted = true;
    video.srcObject = stream;
    video.play().catch((error) => {
      console.warn('[Vision] video.play() failed, camera preview will stay blank:', error.name, error.message);
    });

    const tracker = new VisionSessionTracker({
      onSummary: (summary) => {
        if (!sessionId) return undefined;
        // Fire-and-forget by design (must never block the interview), but a
        // repeatedly failing POST here is exactly what makes the report
        // show "camera not used" despite the camera genuinely working —
        // worth a console trace instead of being fully silent.
        return api.post(`/interview/${sessionId}/vision-summary`, summary).catch((error) => {
          console.warn('[Vision] vision-summary POST failed — this window will be missing from the report:', error);
        });
      },
      onNudge: (nudge) => {
        if (!isTutor) return;
        const item = { id: `vision-${Date.now()}-${Math.random()}`, issue: nudge.issue, detail: nudge.detail };
        setLiveFeedback((current) => [item, ...current].slice(0, MAX_LIVE_FEEDBACK_ITEMS));
      },
      onStatus: (status) => {
        if (!isTutor) return;
        setVisionStatus(status);
        // Nudges are one-shot events (see onNudge above) with no expiry of
        // their own, so a stale "adjust your position" / "look at the
        // camera" can keep showing after the live badge already reads
        // fine again — drop it the moment the condition it warned about
        // clears, instead of waiting for 4 newer items to push it out.
        if (!status.postureFlagged || status.eyeContact) {
          setLiveFeedback((current) => current.filter((item) => {
            if (!status.postureFlagged && item.issue === 'posture_drift') return false;
            if (status.eyeContact && item.issue === 'gaze_away') return false;
            return true;
          }));
        }
      },
    });
    visionTrackerRef.current = tracker;
    tracker.start(video).catch((error) => {
      console.warn('[Vision] FaceLandmarker failed to start — vision tracking disabled for this recording:', error);
    });
  }, [isTutor, sessionId]);

  // Acquires the mic+camera stream once for the whole interview (not once
  // per question) so the camera turns on as soon as the interview starts,
  // not only once the user begins speaking — subsequent calls reuse the
  // already-live stream instead of prompting for permission again.
  const ensureMediaStream = useCallback(async () => {
    if (streamRef.current) return streamRef.current;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: STT_ECHO_CANCELLATION,
        noiseSuppression: STT_NOISE_SUPPRESSION,
        autoGainControl: STT_AUTO_GAIN_CONTROL,
        channelCount: { ideal: 1 },
        sampleRate: { ideal: LIVE_TRANSCRIPT_SAMPLE_RATE },
        sampleSize: { ideal: 16 },
        latency: { ideal: 0 },
      },
      video: {
        width: { ideal: 320 },
        height: { ideal: 240 },
        frameRate: { ideal: 15 },
      },
    });
    streamRef.current = stream;
    startVisionTracking(stream);
    return stream;
  }, [startVisionTracking]);

  const stopPeriodicTranscription = useCallback(() => {
    if (partialIntervalRef.current) {
      clearInterval(partialIntervalRef.current);
      partialIntervalRef.current = null;
    }
  }, []);

  const startPeriodicTranscription = useCallback(() => {
    stopPeriodicTranscription();
    if (!sessionId) return;

    partialIntervalRef.current = window.setInterval(async () => {
      if (mediaRecorderRef.current?.state !== 'recording') return;
      if (!partialChunksRef.current.length) return;
      if (Date.now() - lastDeepgramLiveAtRef.current < 700) return;
      if (isLiveTranscriptConnected) return;

      const header = partialHeaderRef.current ? [partialHeaderRef.current] : [];
      const chunks = [...header, ...partialChunksRef.current];
      const blob = new Blob(chunks, { type: recordingMimeRef.current || 'audio/webm' });
      if (blob.size < 1000) return;

      try {
        const formData = new FormData();
        formData.append('audio', blob, 'partial.webm');
        const response = await api.post(`/interview/${sessionId}/partial-transcript`, formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 15000,
        });
        const transcript = (response.data?.transcript || '').trim();
        if (transcript) {
          liveInterimTranscriptRef.current = transcript;
          liveTranscriptRef.current = liveFinalTranscriptRef.current.trim();
          interimTextRef.current = transcript;
          setLiveTranscript(liveTranscriptRef.current);
          setInterimText(transcript);
        }
      } catch {
        // Ignore partial transcript failures; final upload handles accuracy.
      }
    }, 800);
  }, [isLiveTranscriptConnected, sessionId, stopPeriodicTranscription]);

  useEffect(() => {
    const loadQuestions = async () => {
      try {
        if (!sessionId) {
          router.push('/interview/setup');
          return;
        }
        const response = await api.get(`/interview/${sessionId}/questions`);
        const loaded = Array.isArray(response.data) ? response.data : response.data.questions || [];
        const loadedTotal = Number(response.data?.totalQuestions || sessionStorage.getItem('totalQuestions'));
        if (loadedTotal) setTotalQuestions(loadedTotal);
        if (loaded.length > 0) {
          setQuestions(loaded);
          sessionStorage.setItem('firstQuestion', JSON.stringify(loaded[0]));
          sessionStorage.setItem('totalQuestions', String(loadedTotal || 8));
          setIndex((value) => Math.min(value, loaded.length - 1));
        } else {
          setToast({ type: 'error', message: 'No LLM interview questions were generated.' });
        }
      } catch (err) {
        setToast({ type: 'error', message: err.response?.data?.message || 'Unable to load LLM questions.' });
      } finally {
        setLoading(false);
      }
    };
    loadQuestions();
  }, [router, sessionId]);

  useEffect(() => {
    const timer = setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  // Live speech pace: computed client-side from the real live transcript's
  // word count over actual recording elapsed time — not simulated. Backend
  // Track 1 sends pace nudges (see live_feedback handling below) but no
  // continuous WPM number, so this fills that gap with a real measurement
  // instead of a fake one.
  useEffect(() => {
    if (!isRecording || !recordingStartedAtRef.current) return undefined;
    const interval = setInterval(() => {
      const elapsedMinutes = (Date.now() - recordingStartedAtRef.current) / 60000;
      if (elapsedMinutes < 0.05) return; // avoid wild ratios in the first few seconds
      const wordCount = (liveTranscriptRef.current || '').split(/\s+/).filter(Boolean).length;
      setLiveWpm(Math.round(wordCount / elapsedMinutes));
    }, 1000);
    return () => clearInterval(interval);
  }, [isRecording]);

  useEffect(() => {
    if (isTutor) return undefined;
    setCountdown(90);
    const timer = setInterval(() => setCountdown((value) => Math.max(value - 1, 0)), 1000);
    return () => clearInterval(timer);
  }, [index, isTutor]);

  useEffect(() => {
    if (!isTutor && countdown === 0 && questions.length) {
      handleNext();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [countdown, isTutor]);

  useEffect(() => {
    if (currentQuestion?.questionText) {
      const questionKey = currentQuestion.questionId || `${index}:${currentQuestion.questionText}`;
      if (lastAutoSpokenQuestionRef.current === questionKey) return;
      if (!voiceStarted) return;
      lastAutoSpokenQuestionRef.current = questionKey;
      setAnswerText('');
      setLiveTranscript('');
      setInterimText('');
      liveFinalTranscriptRef.current = '';
      liveInterimTranscriptRef.current = '';
      liveTranscriptRef.current = '';
      interimTextRef.current = '';
      lastDeepgramLiveAtRef.current = 0;
      audioBlobRef.current = null;
      questionEndedAtRef.current = null;
      answerTimingRef.current = null;
      // Not pre-opening the Deepgram socket here — same reasoning as
      // startVoiceInterview above: it would sit idle through this
      // question's TTS playback and hit Deepgram's ~10-12s no-audio
      // timeout before startRecording() (which opens it itself) ever gets
      // to send PCM.
      playQuestionAudio(currentQuestion, { autoRecordAfter: true });
    }
  }, [index, currentQuestion, playQuestionAudio, voiceStarted]);

  useEffect(() => {
    if (currentQuestion?.questionId && voiceStarted) {
      prefetchNextQuestion(currentQuestion);
    }
  }, [currentQuestion, prefetchNextQuestion, voiceStarted]);

  // A question counts toward the report as soon as it's actually shown to
  // the user (this fires here, not for background-prefetched questions —
  // those only ever enter the `questions` array without changing `index`,
  // so this effect never sees them). That way the report includes a
  // question the interview ended on mid-answer, not just ones the user hit
  // Submit for.
  useEffect(() => {
    const questionId = currentQuestion?.questionId;
    if (!questionId || !sessionId) return;
    if (askedQuestionIdsRef.current.has(questionId)) return;
    askedQuestionIdsRef.current.add(questionId);
    // The per-answer camera tally starts when the question is shown.
    visionTrackerRef.current?.markAnswerBoundary();
    api.post(`/interview/${sessionId}/questions/${questionId}/asked`).catch(() => {
      askedQuestionIdsRef.current.delete(questionId);
    });
  }, [currentQuestion, sessionId]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopAllSpeech(false);
      stopLivePcmStream();
      // Also releases the camera/mic hardware (see its own comment).
      stopVisionTracking();
      closeLiveTranscriptSocket();
      stopPeriodicTranscription();
    };
  }, [closeLiveTranscriptSocket, stopAllSpeech, stopLivePcmStream, stopPeriodicTranscription, stopVisionTracking]);

  const elapsedLabel = useMemo(() => {
    const minutes = String(Math.floor(elapsed / 60)).padStart(2, '0');
    const seconds = String(elapsed % 60).padStart(2, '0');
    return `${minutes}:${seconds}`;
  }, [elapsed]);

  const liveTranscriptStatus = isLiveTranscriptConnected || liveTranscript ? 'Deepgram' : '';

  const startRecording = async (options = {}) => {
    if (isRecording) return;
    const automatic = Boolean(options.automatic);
    const liveReady = openLiveTranscriptSocket()
      .then((socket) => ({ socket }))
      .catch((error) => ({ error }));
    try {
      // Reuses the mic+camera stream acquired up-front when the interview
      // started (see ensureMediaStream/startVoiceInterview) instead of
      // requesting getUserMedia again for every question — camera/mic stay
      // live across the whole interview, not just while answering.
      const stream = await ensureMediaStream();
      // MediaRecorder must be constructed with an audio-only mimeType
      // ('audio/webm;codecs=opus') since only the audio track is uploaded
      // for transcription — but `stream` now also carries a video track
      // (for the camera preview/vision tracking above). Chrome throws
      // "Failed to execute 'start' on 'MediaRecorder'" if a video track is
      // present on a stream recorded with an audio-only mimeType, so record
      // from an audio-only sub-stream instead of `stream` itself.
      const audioOnlyStream = new MediaStream(stream.getAudioTracks());
      audioChunksRef.current = [];
      audioBlobRef.current = null;
      liveFinalTranscriptRef.current = '';
      liveInterimTranscriptRef.current = '';
      liveTranscriptRef.current = '';
      interimTextRef.current = '';

      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : MediaRecorder.isTypeSupported('audio/webm')
        ? 'audio/webm'
        : 'audio/ogg';
      recordingMimeRef.current = mimeType;

      const recorder = new MediaRecorder(audioOnlyStream, {
        mimeType,
        audioBitsPerSecond: 128000,
      });
      mediaRecorderRef.current = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data);
          if (!partialHeaderRef.current) {
            partialHeaderRef.current = event.data;
          } else {
            partialChunksRef.current.push(event.data);
            if (partialChunksRef.current.length > 20) {
              partialChunksRef.current.shift();
            }
          }
        }
      };
      recorder.onstop = () => {
        if (answerTimingRef.current) answerTimingRef.current.recordingStopMs = Date.now();
        audioBlobRef.current = new Blob(audioChunksRef.current, { type: mimeType });
        // Camera/mic stay live for the rest of the interview — only
        // stopped in endInterview()/unmount, not after each answer.
        partialChunksRef.current = [];
        partialHeaderRef.current = null;
      };
      setAnswerText('');
      liveTranscriptRef.current = '';
      interimTextRef.current = '';
      setLiveTranscript('');
      setInterimText('');
      setLiveFeedback([]);
      setFillerWordCount(0);
      setLiveWpm(null);
      recordingStartedAtRef.current = Date.now();
      answerTimingRef.current = { recordingStartMs: recordingStartedAtRef.current, recordingStopMs: null };
      prefetchNextQuestion(currentQuestion);
      recorder.start(500);
      setIsRecording(true);
      startPeriodicTranscription();

      // Start PCM capture immediately so audio spoken before the WebSocket handshake
      // completes is buffered in pendingPcmRef and flushed when the socket opens.
      startLivePcmStream(stream).catch(() => {});

      liveReady
        .then(({ error }) => {
          if (error) throw error;
          // Socket is now open; buffered chunks flush automatically on the next onChunk tick.
        })
        .catch((error) => {
          pendingPcmRef.current = [];
          stopLivePcmStream();
          closeLiveTranscriptSocket();
          setToast({
            type: 'success',
            title: 'Recording',
            message: automatic
              ? 'Mic is recording. Live transcript is reconnecting in the background.'
              : error?.message
              ? `Mic is recording. Live transcript is unavailable: ${error.message}`
              : 'Mic is recording. Live transcript is unavailable.',
          });
        });
    } catch (error) {
      liveReady.catch(() => {});
      stopLivePcmStream();
      // Only tear down camera/mic if we never got a stream at all — a
      // failure here (e.g. MediaRecorder construction) shouldn't kill the
      // camera feed that's been running since the interview started.
      if (!streamRef.current) {
        stopVisionTracking();
      }
      closeLiveTranscriptSocket();
      setIsRecording(false);
      setToast({ type: 'error', message: error.message || 'Microphone/camera access denied. Please allow access and try again.' });
    }
  };

  useEffect(() => {
    startRecordingRef.current = startRecording;
  });

  const stopRecordingAsync = () =>
    new Promise((resolve) => {
      const recorder = mediaRecorderRef.current;
      if (!recorder || recorder.state === 'inactive') {
        setIsRecording(false);
        stopLivePcmStream();
        finalizeLiveTranscript().finally(() => {
          closeLiveTranscriptSocket();
          stopPeriodicTranscription();
          resolve(audioBlobRef.current);
        });
        return;
      }

      const chunks = [...audioChunksRef.current];
      const capturedMime = recorder.mimeType || 'audio/webm';
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data);
      };
      recorder.onstop = () => {
        if (answerTimingRef.current) answerTimingRef.current.recordingStopMs = Date.now();
        const blob = new Blob(chunks, { type: capturedMime });
        audioBlobRef.current = blob;
        // Camera/mic stay live for the rest of the interview — only
        // stopped in endInterview()/unmount, not after each answer.
        recordingStartedAtRef.current = null;
        setIsRecording(false);
        stopLivePcmStream();
        // Wait (bounded) for Deepgram's trailing final before closing the
        // socket — otherwise the last second or so of speech is read into
        // the transcript before it's even arrived. See finalizeLiveTranscript.
        finalizeLiveTranscript().finally(() => {
          closeLiveTranscriptSocket();
          stopPeriodicTranscription();
          resolve(blob);
        });
      };

      try {
        recorder.stop();
      } catch {
        stopLivePcmStream();
        finalizeLiveTranscript().finally(() => {
          closeLiveTranscriptSocket();
          stopPeriodicTranscription();
          resolve(null);
        });
      }
    });

  const stopRecording = async () => {
    await stopRecordingAsync();
  };

  const startVoiceInterview = async () => {
    if (!currentQuestion) return;
    setVoiceStarted(true);
    lastAutoSpokenQuestionRef.current = currentQuestion.questionId || `${index}:${currentQuestion.questionText}`;
    // Camera/mic turn on here, right as the interview starts — not later,
    // when the user first speaks (that used to happen implicitly inside
    // startRecording, called only after the question audio finished).
    //
    // Deliberately NOT opening the Deepgram live-transcript socket this
    // early: Deepgram closes the connection with a 1011 timeout error if it
    // doesn't receive audio within ~10-12s of connecting, and PCM streaming
    // doesn't start until startRecording() runs — after the camera/mic
    // permission prompt above resolves AND the question's TTS audio
    // finishes playing. Opening it here reliably blew past that timeout.
    // startRecording() (called automatically once TTS ends) opens the
    // socket itself, right before it starts sending PCM.
    try {
      await ensureMediaStream();
    } catch (error) {
      setToast({ type: 'error', message: error.message || 'Microphone/camera access denied. Please allow access and try again.' });
    }
    await playQuestionAudio(currentQuestion, { autoRecordAfter: true });
  };

  // The interview now starts fully automatically — the user already
  // confirmed readiness in the "Ready to start?" prompt on the mode-
  // selection screen, so no further click is needed here.
  useEffect(() => {
    if (!currentQuestion || voiceStarted || loading) return undefined;
    const timer = window.setTimeout(() => {
      startVoiceInterview();
    }, 250);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentQuestion, loading, voiceStarted]);

  // Uploads the current question's recording. Shared by Next/Finish and the
  // End button, so ending mid-answer saves that answer instead of dropping it.
  const submitAnswerRequest = async (blob) => {
    const formData = new FormData();
    formData.append('questionId', currentQuestion.questionId);
    // This answer's own recording length, not `elapsed` (that is the
    // whole interview's running clock).
    const timing = answerTimingRef.current;
    if (timing?.recordingStartMs) {
      const stopMs = timing.recordingStopMs || Date.now();
      formData.append('duration', String(Math.max(0, (stopMs - timing.recordingStartMs) / 1000)));
      formData.append('recordingStartMs', String(timing.recordingStartMs));
    }
    if (questionEndedAtRef.current) {
      formData.append('questionEndMs', String(questionEndedAtRef.current));
    }
    const audioExtension = blob.type.includes('ogg') ? 'ogg' : 'webm';
    formData.append('audio', blob, `answer.${audioExtension}`);
    const socketTranscript = liveFinalTranscriptRef.current.trim();
    if (socketTranscript) {
      formData.append('liveTranscript', socketTranscript);
    }
    // This answer's own camera tally (eye contact, calmness, posture, looking
    // away); omitted without a camera or face, and the answer is then scored
    // without camera data. Both modes.
    const vision = visionTrackerRef.current?.takeAnswerSummary(Number(currentQuestion.order || index + 1));
    if (vision) {
      formData.append('vision', JSON.stringify(vision));
    }

    const response = await api.post(`/interview/${sessionId}/answer`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 60000,
    });
    audioBlobRef.current = null;
    return { response, socketTranscript };
  };

  const handleNext = async () => {
    if (!currentQuestion || submitting) return;

    const submitStartedAt = performance.now();
    const nextWasPrefetched = Boolean(questions[index + 1]);
    stopAllSpeech();
    setSubmitting(true);
    try {
      const blob = isRecording ? await stopRecordingAsync() : audioBlobRef.current;
      if (!blob || blob.size <= 1000) {
        setToast({ type: 'error', message: 'Record your answer before moving to the next question.' });
        return;
      }

      const { response, socketTranscript } = await submitAnswerRequest(blob);
      if (process.env.NODE_ENV !== 'production' && response.data.nextQuestion) {
        // Dev-only timing: the wait the user actually sees between pressing
        // submit and the next question being ready.
        console.debug(
          `[PrepPilot timing] submit -> next question ready: ${Math.round(performance.now() - submitStartedAt)} ms `
          + `(next question ${nextWasPrefetched ? 'was prefetched' : 'generated during submit'})`
        );
      }

      const transcript = (response.data.serverTranscript || response.data.transcript || socketTranscript || '').trim();
      setAnswerText(transcript);
      liveFinalTranscriptRef.current = '';
      liveInterimTranscriptRef.current = '';
      liveTranscriptRef.current = '';
      interimTextRef.current = '';
      setLiveTranscript('');
      setInterimText('');
      lastDeepgramLiveAtRef.current = 0;
      setLastTranscript({
        order: index + 1,
        questionText: currentQuestion.questionText,
        transcript,
      });
      if (response.data.totalQuestions) {
        setTotalQuestions(Number(response.data.totalQuestions));
        sessionStorage.setItem('totalQuestions', String(response.data.totalQuestions));
      }

      if (response.data.nextQuestion) {
        setQuestions((current) => {
          const exists = current.some((item) => item.questionId === response.data.nextQuestion.questionId);
          return exists ? current : [...current, response.data.nextQuestion];
        });
        setIndex((value) => value + 1);
      } else {
        await endInterview();
      }
    } catch (err) {
      setToast({ type: 'error', message: err.response?.data?.message || 'Unable to submit Deepgram transcription.' });
    } finally {
      setSubmitting(false);
    }
  };

  const endInterview = async () => {
    // An answer recorded (or still recording) for the current question gets
    // saved and evaluated like any other — ending must not discard it.
    // After Next/Finish already submitted, audioBlobRef is null and this
    // is a no-op.
    const blob = isRecording ? await stopRecordingAsync() : audioBlobRef.current;
    if (blob && blob.size > 1000 && currentQuestion) {
      setSubmitting(true);
      try {
        await submitAnswerRequest(blob);
      } catch (err) {
        setToast({ type: 'error', message: err.response?.data?.message || 'Your last answer could not be saved.' });
      } finally {
        setSubmitting(false);
      }
    }
    stopLivePcmStream();
    const finalVisionFlush = stopVisionTracking();
    closeLiveTranscriptSocket();
    stopAllSpeech();
    // Let the final vision window reach the backend before /end scores the
    // session, but never let a slow or failed request hold up ending.
    await Promise.race([
      finalVisionFlush.catch(() => {}),
      new Promise((resolve) => setTimeout(resolve, FINAL_VISION_FLUSH_TIMEOUT_MS)),
    ]);
    try {
      await api.post(`/interview/${sessionId}/end`);
      router.push(`/interview/${sessionId}/summary`);
    } catch (err) {
      setToast({ type: 'error', message: err.response?.data?.message || 'Unable to end interview.' });
    }
  };

  if (loading) return <SkeletonLoader rows={4} />;

  if (!currentQuestion) {
    return (
      <div className="screen-stack interview-screen">
        <Toast toast={toast} onClose={() => setToast(null)} />
        <section className="panel empty-state">
          <h2>No LLM questions generated</h2>
          <p>Check your Groq API key and create a new interview setup.</p>
          <button className="gradient-button" onClick={() => router.push('/interview/setup')}>Create New Interview</button>
        </section>
      </div>
    );
  }

  return (
    <div className="screen-stack interview-screen">
      <Toast toast={toast} onClose={() => setToast(null)} />

      <section className="interview-grid">
        <article className="panel interviewer-panel">
          <div className={`ai-avatar${isAiSpeaking ? ' ai-avatar--speaking' : ''}`}>
            <span>AI</span>
          </div>

          <p className="eyebrow">Question {index + 1} of {totalQuestions}</p>
          <h2>{currentQuestion.questionText}</h2>
          {currentQuestion.adaptiveNote && <p className="muted">{currentQuestion.adaptiveNote}</p>}

          <div className="speech-controls">
            {isAiSpeaking ? (
              <div className="ai-speaking-indicator">
                <span className="speaking-dot" />
                <span className="speaking-dot" />
                <span className="speaking-dot" />
                <span className="speaking-label">Deepgram is speaking...</span>
              </div>
            ) : (
              <button
                type="button"
                className={`secondary-button replay-btn${!voiceStarted ? ' voice-start-btn' : ''}`}
                onClick={voiceStarted ? () => playQuestionAudio(currentQuestion) : startVoiceInterview}
                title={voiceStarted ? 'Replay Deepgram question audio' : 'Start Deepgram voice interview'}
              >
                <svg viewBox="0 0 24 24" fill="currentColor" width="16" height="16" aria-hidden="true">
                  <path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02z"/>
                </svg>
                {voiceStarted ? 'Replay Question' : 'Start Voice Interview'}
              </button>
            )}
          </div>
        </article>

        <article className="camera-panel">
          <div className="camera-box">
            {/* Fills the whole camera-box as the main on-screen feed, with
                the badge/mic/feedback/transcript overlays painted above it
                (see .vision-preview and its sibling z-index rules in
                App.css). Also feeds VisionSessionTracker's local MediaPipe
                FaceLandmarker sampling — never uploaded, only aggregated
                summaries are. */}
            <video ref={videoRef} className="vision-preview" muted playsInline autoPlay />
            <span className={isTutor ? 'recording-badge' : 'mock-badge'}>
              <i /> {isTutor ? 'Recording' : 'Mock Interview in Progress'}
            </span>

            {/* All live coaching feedback (speech pace/pause/filler/tone
                nudges from voice.live_tracker, and eye-contact/posture
                nudges from VisionSessionTracker) surfaces here, over the
                camera feed, instead of a separate panel. */}
            {isTutor ? (
              <div className="camera-feedback-overlay">
                <h4>Live Coaching</h4>
                {/* Continuous readout (~every 400ms) — always shows the
                    current expression/smile/eye-contact/posture read, so
                    this panel doesn't sit empty between the rarer sustained
                    nudges below. */}
                {visionStatus && !visionStatus.faceDetected && (
                  <div className="camera-vision-status camera-vision-status--warning">
                    <p>No face detected — move into frame</p>
                  </div>
                )}
                {visionStatus && visionStatus.faceDetected && (
                  <div className="camera-vision-status">
                    <p>
                      Expression <strong>{EXPRESSION_LABELS[visionStatus.expression] || 'Neutral'}</strong>
                      {visionStatus.smiling ? ' · Smiling' : ''}
                    </p>
                    <p>Eye contact <strong>{visionStatus.eyeContact ? 'Maintained' : 'Look at the camera'}</strong></p>
                    <p>Posture <strong>{visionStatus.postureFlagged ? 'Adjust position' : 'Centered'}</strong></p>
                  </div>
                )}
                {liveFeedback.length > 0 ? (
                  liveFeedback.map((item) => <p key={item.id}>{item.detail}</p>)
                ) : (
                  !visionStatus && (
                    <p className="muted">Keep speaking — real-time feedback on pace, pauses, filler words, tone, eye contact, and posture will appear here.</p>
                  )
                )}
                <div className="camera-feedback-metrics">
                  {isRecording && liveWpm !== null && <span>Pace <strong>{liveWpm} WPM</strong></span>}
                  <span>Fillers <strong>{fillerWordCount}</strong></span>
                </div>
              </div>
            ) : (
              <div className="camera-feedback-overlay camera-feedback-overlay--hints-off">No Hints Active</div>
            )}

            <div className="mic-area">
              <button
                type="button"
                className={`mic-button${isRecording ? ' mic-button--recording' : ''}`}
                onClick={isRecording ? stopRecording : startRecording}
                disabled={!voiceStarted || isAiSpeaking || submitting}
                title={isRecording ? 'Stop recording' : 'Start recording your answer'}
              >
                {isRecording ? (
                  <svg viewBox="0 0 24 24" fill="currentColor" width="32" height="32" aria-hidden="true">
                    <rect x="6" y="6" width="12" height="12" rx="2"/>
                  </svg>
                ) : (
                  <svg viewBox="0 0 24 24" fill="currentColor" width="32" height="32" aria-hidden="true">
                    <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3z"/>
                    <path d="M17 11c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
                  </svg>
                )}
              </button>

              <p className="mic-label">
                {isRecording
                  ? 'Recording... tap to stop'
                  : !voiceStarted
                  ? 'Start the voice interview first'
                  : isAiSpeaking
                  ? 'Wait for Deepgram question audio...'
                  : submitting
                  ? 'Sending to Deepgram...'
                  : 'Mic starts automatically after each question'}
              </p>

              {isRecording && (
                <div className="waveform mic-waveform">
                  {[1, 2, 3, 4, 5, 6, 7].map((bar) => <span key={bar} />)}
                </div>
              )}
            </div>

            {answerText && !isRecording ? (
              <div className="transcript-box">
                <p className="transcript-label">Final Deepgram Transcript</p>
                <p className="transcript-text">{answerText}</p>
              </div>
            ) : (liveTranscript || interimText) ? (
              <div className="transcript-box transcript-box--live">
                <p className="transcript-label">
                  Live Answer Transcript
                  {liveTranscriptStatus && <span className="transcript-status">{liveTranscriptStatus}</span>}
                </p>
                <p className="transcript-text">
                  {liveTranscript}
                  {interimText && (
                    <span className="transcript-interim">{liveTranscript ? ' ' : ''}{interimText}</span>
                  )}
                  {isRecording && <span className="transcript-cursor" aria-hidden="true" />}
                </p>
              </div>
            ) : isRecording ? (
              <div className="transcript-box transcript-box--live">
                <p className="transcript-label">
                  Live Answer Transcript
                  {liveTranscriptStatus && <span className="transcript-status">{liveTranscriptStatus}</span>}
                </p>
                <p className="transcript-text transcript-text--muted">Listening for your answer...</p>
              </div>
            ) : lastTranscript ? (
              <div className="transcript-box transcript-box--recent">
                <p className="transcript-label">Last Answer Transcript - Question {lastTranscript.order}</p>
                <p className="transcript-question">{lastTranscript.questionText}</p>
                <p className="transcript-text">{lastTranscript.transcript}</p>
              </div>
            ) : (
              !isRecording && (
                <div className="camera-placeholder">
                  <strong>Speak Your Answer</strong>
                  <p>Tap the microphone and PrepPilot will transcribe your answer through Deepgram.</p>
                </div>
              )
            )}
          </div>
        </article>
      </section>

      <footer className="session-bar">
        <strong>{isTutor ? `Elapsed ${elapsedLabel}` : `Question timer ${countdown}s`}</strong>
        <div>
          <button type="button" className="secondary-button danger-outline" onClick={endInterview} disabled={submitting}>
            End Interview
          </button>
          <button
            type="button"
            className="gradient-button"
            disabled={submitting || isAiSpeaking}
            onClick={handleNext}
          >
            {submitting
              ? 'Submitting...'
              : index + 1 >= totalQuestions
              ? 'Finish Interview'
              : 'Next Question'}
          </button>
        </div>
      </footer>
    </div>
  );
};

export default InterviewSession;
