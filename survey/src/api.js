import { createClient } from '@supabase/supabase-js';
import { clientErrors } from './config';

const url = import.meta.env.VITE_SUPABASE_URL;
const publicKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;
const mode = __SURVEY_MODE__;
const hosted = mode === 'pilot' || mode === 'research';
let client;
const key = 'muze-survey-local-id';
let sessionPromise;

export async function session() {
  if (mode !== 'development' && (!hosted || !url || !publicKey)) {
    throw new Error('설문 서버 연결 설정을 확인해 주세요.');
  }
  if (!hosted) {
    let id = localStorage.getItem(key);
    if (!id) {
      id = crypto.randomUUID().replaceAll('-', '');
      localStorage.setItem(key, id);
    }
    return { id, token: null };
  }
  if (!sessionPromise) {
    sessionPromise = (async () => {
      client ??= createClient(url, publicKey);
      let { data, error } = await client.auth.getSession();
      if (error) throw error;
      if (!data.session) ({ data, error } = await client.auth.signInAnonymously());
      if (error || !data.session) throw error ?? new Error(clientErrors.anonymousSession);
      return { id: data.session.user.id, token: data.session.access_token };
    })().finally(() => { sessionPromise = null; });
  }
  return sessionPromise;
}

export async function newSession() {
  if (!hosted) {
    localStorage.setItem(key, crypto.randomUUID().replaceAll('-', ''));
    return;
  }
  const { data, error } = await client.auth.signInAnonymously();
  if (error || !data.session) throw error ?? new Error(clientErrors.anonymousSession);
}

export async function request(action, values = {}) {
  const current = await session();
  const response = await fetch('/api/survey', {
    method: 'POST',
    ...(action === 'save' ? { keepalive: true, signal: AbortSignal.timeout(20000) } : {}),
    headers: {
      'Content-Type': 'application/json',
      ...(current.token ? { Authorization: `Bearer ${current.token}` } : {}),
    },
    body: JSON.stringify({ ...values, action, session: current.id, mode }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || clientErrors.connection);
    error.status = response.status;
    throw error;
  }
  if (!data.confirmationRequired && (data.mode !== mode || (action === 'finish' && data.completed !== true))) {
    throw new Error(clientErrors.connection);
  }
  return { data, id: current.id };
}

export function surveyErrorMessage(error, action) {
  if (import.meta.env.DEV && mode === 'development') return error.message || clientErrors.connection;
  if (error.status === 409) return clientErrors.responseChanged;
  return clientErrors.actionFailed[action] ?? clientErrors.connection;
}

export function canResetDevelopmentSession(mode) {
  return import.meta.env.DEV && !hosted && mode === 'development';
}

export function resetDevelopmentSession(mode) {
  if (!canResetDevelopmentSession(mode)) return;
  localStorage.setItem(key, crypto.randomUUID().replaceAll('-', ''));
  window.location.reload();
}
