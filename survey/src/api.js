import { createClient } from '@supabase/supabase-js';
import { clientErrors, contextCopy, CONTEXT_SURVEY_VERSION } from './config';

const url = import.meta.env.VITE_SUPABASE_URL;
const publicKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;
const mode = __SURVEY_MODE__;
const hosted = mode === 'pilot' || mode === 'research';
let client;
const key = 'muze-survey-local-id';
let sessionPromise;

export async function session(recover = false) {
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
      if (error && (!recover || ![400, 401, 403].includes(error.status))) throw error;
      if (!data.session && recover) ({ data, error } = await client.auth.signInAnonymously());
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
  const opening = action === 'open_attempt';
  let identity;
  let refreshed = false;
  for (const wait of [0, 400, 1200]) {
    if (wait) await new Promise(resolve => setTimeout(resolve, wait));
    try {
      let current = await session(opening);
      if (identity && identity !== current.id) throw Object.assign(new Error(clientErrors.connection), { status: 409 });
      identity = current.id;
      const send = () => fetch('/api/survey', {
        method: 'POST',
        signal: AbortSignal.timeout(action === 'prepare_attempt' ? 65000 : 20000),
        headers: {
          'Content-Type': 'application/json',
          ...(current.token ? { Authorization: `Bearer ${current.token}` } : {}),
        },
        body: JSON.stringify({ ...values, action, session: current.id, mode }),
      });
      let response = await send();
      if (hosted && response.status === 401 && !refreshed) {
        refreshed = true;
        const { data, error } = await client.auth.refreshSession();
        if (data.session?.user.id === current.id) {
          current = { id: current.id, token: data.session.access_token };
          response = await send();
        } else if (opening && (!error || [400, 401, 403].includes(error.status))) {
          await newSession();
          current = await session();
          identity = current.id;
          response = await send();
        }
      }
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw Object.assign(new Error(data.error || clientErrors.connection), { status: response.status });
      }
      if (!data.confirmationRequired && (data.mode !== mode || (action === 'submit_attempt' && data.completed !== true))) {
        throw new Error(clientErrors.connection);
      }
      return { data, id: current.id };
    } catch (error) {
      if (wait === 1200 || (error.status && error.status !== 429 && error.status < 500)) throw error;
    }
  }
}

export function surveyErrorMessage(error, action) {
  if (action === 'prepare' && error.status === 422) return contextCopy.tooLong;
  if (import.meta.env.DEV && mode === 'development') return error.message || clientErrors.connection;
  if (error.status === 409) return clientErrors.responseChanged;
  if (__SURVEY_VERSION__ === CONTEXT_SURVEY_VERSION && error.status === 403 && action === 'start') {
    return '한국 내 만 18세 이상 참가자만 이 설문에 참여할 수 있습니다.';
  }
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
