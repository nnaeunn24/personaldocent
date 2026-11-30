import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { canResetDevelopmentSession, newSession, request, resetDevelopmentSession, surveyErrorMessage } from './api';
import {
  artworks, artworkCopy, buttons, clientErrors, completionCopy, contextCopy, explanationLabels as labels,
  finalCopy, homeCopy, profile, profileHint, ratingCopy, ratings, scaleCopy, serviceIntentCopy,
} from './config';
import { consent } from './consent';
import './style.css';

const surveySteps = ['consent','why','what','how','viewA','rateA','viewB','rateB','final'];
const contextSteps = [...surveySteps.slice(0, 4), 'context', ...surveySteps.slice(4)];
const consentVersion = __SURVEY_VERSION__ === '6' ? consent.contextVersion : consent.version;
const localKey = id => `muze-survey-draft:${id}`;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

function Button({ children, outline, ...props }) {
  return <button type="button" className={outline ? 'button outline' : 'button'} {...props}>{children}</button>;
}

function Choices({ name, groupLabel, options, value, change }) {
  return <div className="choices" role="radiogroup" aria-label={groupLabel}>
    {options.map(([code, text]) => <label className={code === value ? 'choice chosen' : 'choice'} key={code}>
      <input type="radio" name={name} checked={code === value} onChange={() => change(code)} />
      <span>{text}</span><img alt="" width="17" height="17" src={code === value ? '/assets/radio-selected.svg' : '/assets/radio.svg'} />
    </label>)}
  </div>;
}

function Scale({ name, groupLabel, value, change }) {
  return <>
    <div className="scale" role="radiogroup" aria-label={groupLabel}>
      {Array.from({ length: 7 }, (_, i) => i + 1).map(n => <label className={n === value ? 'marked' : ''} key={n}>
        <input type="radio" name={name} checked={n === value} onChange={() => change(n)} aria-label={`${n}${scaleCopy.pointSuffix}`} />
        <span>{n}</span>
      </label>)}
    </div>
    <div className="legend">
      {scaleCopy.agreement.map((label, i) => <span key={i}>{label}</span>)}
    </div>
  </>;
}

function Question({ text, children }) {
  return <section className="question"><h2 className="question-title">{text}</h2>{children}</section>;
}

function Artwork({ item }) {
  if (!item) return null;
  const art = artworks[item.artwork_id];
  return <article className="art">
    <img className="artwork" src={art.image} alt={artworkCopy.alt(art.title)} width="350" height="278" />
    <header><h2>{art.title}</h2><p className="muted">{artworkCopy.credit(art.year)}</p></header>
    <div className="docent">{item.docent_text.split(/\r?\n(?:[ \t]*\r?\n)+/).map((paragraph, i) => <p key={i}>{paragraph}</p>)}</div>
  </article>;
}

function Replay({ items }) {
  return <div className="replays">{items.map(item => <details key={item.explanation_label}>
    <summary>{labels[item.explanation_label]}{ratingCopy.replaySuffix}</summary><Artwork item={item} />
  </details>)}</div>;
}

function PosterCarousel() {
  const drag = useRef(null);
  const [selected, setSelected] = useState(0);
  function nearest(track) {
    const center = track.getBoundingClientRect().left + track.clientWidth / 2;
    return Array.from(track.children).reduce((best, slide, index) => {
      const bounds = slide.getBoundingClientRect();
      const distance = Math.abs(bounds.left + bounds.width / 2 - center);
      return distance < best.distance ? { index, distance } : best;
    }, { index: 0, distance: Infinity }).index;
  }
  function snap(track, index) {
    track.children[index]?.scrollIntoView({ inline: 'center', block: 'nearest', behavior: 'smooth' });
  }
  function endDrag(event) {
    const track = event.currentTarget;
    if (drag.current?.id !== event.pointerId) return;
    drag.current = null;
    track.classList.remove('dragging');
    snap(track, nearest(track));
  }
  return <div className="posters">
    <div className="poster-track" tabIndex="0" role="region" aria-label={homeCopy.galleryLabel}
      onScroll={event => setSelected(nearest(event.currentTarget))}
      onKeyDown={event => {
        if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
        event.preventDefault();
        const index = selected + (event.key === 'ArrowRight' ? 1 : -1);
        snap(event.currentTarget, Math.max(0, Math.min(homeCopy.posters.length - 1, index)));
      }}
      onPointerDown={event => {
        if (event.pointerType !== 'mouse' || event.button !== 0) return;
        const track = event.currentTarget;
        drag.current = { id: event.pointerId, x: event.clientX, scroll: track.scrollLeft };
        track.setPointerCapture(event.pointerId);
        track.classList.add('dragging');
      }}
      onPointerMove={event => {
        if (drag.current?.id !== event.pointerId) return;
        event.currentTarget.scrollLeft = drag.current.scroll + drag.current.x - event.clientX;
      }}
      onPointerUp={endDrag} onPointerCancel={endDrag} onLostPointerCapture={endDrag}>
      {homeCopy.posters.map(({ src, position }, index) => <div className={index === selected ? 'poster-slide active' : 'poster-slide'} key={src}>
        <img src={src} style={{ objectPosition: position }} alt="" draggable="false" width="242" height="344" />
      </div>)}
    </div>
    <div className="pocket" aria-hidden="true" />
  </div>;
}

function DevelopmentReset({ mode, busy }) {
  if (!canResetDevelopmentSession(mode)) return null;
  return <button className="development-reset" type="button" disabled={busy}
    onClick={() => resetDevelopmentSession(mode)}>{buttons.resetDevelopment}</button>;
}

function Home({ start, busy, error }) {
  return <main className="home" data-node-id="218:857">
    <header className="brand">{homeCopy.brand}</header>
    <PosterCarousel />
    <section className="home-copy"><h1>{homeCopy.title}</h1><p className="muted">{homeCopy.subtitle}</p>
      <Button outline disabled={busy} onClick={start}>{busy ? buttons.loading : buttons.start}</Button>
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  </main>;
}

function Preparation({ back }) {
  return <main className="screen preparation" data-node-id="345:4025">
    <header className="top">
      <button aria-label={buttons.previousScreen} className="back" type="button" onClick={back}>
        <img src="/assets/preparation-back.svg" alt="" />
      </button>
    </header>
    <section className="preparation-message" role="status">
      <div className="preparation-dots" aria-hidden="true">
        {[0, 1, 2].map(index => <span key={index} style={{ '--index': index }}>
          <img src="/assets/preparation-dots.svg" alt="" width="47" height="9" />
        </span>)}
      </div>
      <h1>작품 감상을 준비하고 있어요.</h1>
      <p>잠시만 기다려 주세요.</p>
    </section>
  </main>;
}

function App() {
  const [current, setCurrent] = useState(null);
  const [draft, setDraft] = useState(null);
  const [context, setContext] = useState(null);
  const [pendingProfile, setPendingProfile] = useState(null);
  const [serviceIntent, setServiceIntent] = useState(null);
  const [onHome, setOnHome] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [saveError, setSaveError] = useState('');
  const [preparing, setPreparing] = useState(false);
  const heading = useRef(null);
  const requestLock = useRef(false);
  const server = useRef(null);
  const local = useRef(null);
  const writer = useRef(null);
  const preparationBack = useRef(null);
  const skipPreparationDelay = useRef(null);

  function cache() {
    if (!server.current || server.current.completed) return;
    try {
      localStorage.setItem(localKey(server.current.id), JSON.stringify(local.current));
    } catch {
      // Keep the active draft and queue usable even if browser storage is unavailable.
    }
  }

  function showDraft(next) {
    local.current.draft = next;
    setDraft(next);
    cache();
  }

  function adopt({ data, id }, restore = false) {
    let cached = local.current;
    if (restore) {
      try { cached = JSON.parse(localStorage.getItem(localKey(id))); }
      catch { cached = null; }
    }
    const matches = cached?.mode === data.mode && cached.surveyVersion === data.surveyVersion;
    const canResume = restore && matches && data.draft.consent && !data.personalizedLabel && !data.completed;
    const resumable = canResume &&
      (cached.revision === data.revision || cached.inFlight?.revision + 1 === data.revision);
    const stale = canResume && !resumable &&
      Boolean(cached.inFlight || cached.pending);
    const preserve = resumable || stale;
    server.current = { ...data, id };
    local.current = {
      mode: data.mode, surveyVersion: data.surveyVersion,
      revision: preserve ? cached.revision : data.revision,
      draft: preserve ? cached.draft : data.draft,
      pending: preserve ? cached.pending ?? null : null,
      inFlight: preserve ? cached.inFlight ?? null : null,
      pendingProfile: preserve ? cached.pendingProfile ?? null : null,
      preparationShown: matches && cached.preparationShown,
      serviceIntent: data.personalizedLabel && matches ? cached.serviceIntent ?? null : null,
    };
    setCurrent(server.current);
    setDraft(local.current.draft);
    setPendingProfile(local.current.pendingProfile);
    setServiceIntent(local.current.serviceIntent);
    if (stale) setSaveError(clientErrors.draftConflict);
    try {
      if (data.completed) localStorage.removeItem(localKey(id));
    } catch { /* Continue with the active session. */ }
    cache();
    return resumable;
  }

  function drain() {
    if (writer.current) return writer.current;
    writer.current = (async () => {
      const record = local.current;
      while (record?.pending || record?.inFlight) {
        if (!record.inFlight) {
          record.inFlight = { revision: record.revision, draft: record.pending };
          record.pending = null;
          cache();
        }
        let response;
        for (const retryDelay of [0, 350, 1000]) {
          if (retryDelay) await delay(retryDelay);
          try {
            response = await request('save', record.inFlight);
            break;
          } catch (failure) {
            const retryable = !failure.status || failure.status === 429 || failure.status >= 500 ||
              (failure.status === 409 && retryDelay === 0);
            if (!retryable || retryDelay === 1000) throw failure;
          }
        }
        const { data, id } = response;
        if (id !== server.current.id || data.completed || data.personalizedLabel ||
            data.revision !== record.inFlight.revision + 1) {
          throw Object.assign(new Error(clientErrors.draftConflict), { status: 409 });
        }
        record.revision = data.revision;
        record.inFlight = null;
        server.current = { ...server.current, revision: data.revision };
        cache();
      }
      setSaveError('');
    })().catch(failure => {
      setSaveError(failure.status === 409 ? clientErrors.draftConflict : clientErrors.draftPending);
      throw failure;
    }).finally(() => { writer.current = null; });
    return writer.current;
  }

  const saveInBackground = () => { drain().catch(() => {}); };

  function queueDraft(next) {
    local.current.pending = next;
    showDraft(next);
    saveInBackground();
  }

  async function perform(action, values = {}, restore = false, transition = false) {
    if (requestLock.current) return;
    requestLock.current = true;
    setBusy(true);
    setError('');
    setConflict(false);
    const startedAt = performance.now();
    if (transition) {
      local.current.preparationShown = true;
      cache();
      setPreparing(true);
    }
    try {
      if (action !== 'start') {
        await drain();
        values = { ...values, revision: server.current.revision };
      } else if (!restore) {
        // A manual reload replaces the cached draft only after the server responds.
        await writer.current?.catch(() => {});
      }
      if (action === 'start') values = { ...values, consentVersion };
      let response = await request(action, values);
      if (action === 'start' && restore && response.data.completed) {
        const completedId = response.id;
        await newSession();
        response = await request('start', values);
        if (response.id === completedId || response.data.completed) throw new Error(clientErrors.connection);
      }
      if (response.data.confirmationRequired) {
        if (!window.confirm(contextCopy.confirmChange)) return;
        response = await request(action, { ...values, confirmChange: true });
      }
      if (transition && !preparationBack.current) {
        await new Promise(resolve => {
          const timer = setTimeout(resolve, Math.max(0, 1600 - (performance.now() - startedAt)));
          skipPreparationDelay.current = () => { clearTimeout(timer); resolve(); };
        });
      }
      const resumePending = adopt(response, restore);
      if (action === 'start') {
        setAgreed(false);
        setOnHome(false);
      }
      if (action === 'consent') setAgreed(false);
      if (action === 'prepare') {
        setContext(values.context);
        if (preparationBack.current) queueDraft({ ...local.current.draft, step: preparationBack.current });
      }
      if (resumePending && (local.current.pending || local.current.inFlight)) saveInBackground();
      if (action === 'start' && !restore) setSaveError('');
    } catch (failure) {
      setError(surveyErrorMessage(failure, action));
      setConflict(failure.status === 409);
    } finally {
      skipPreparationDelay.current = null;
      preparationBack.current = null;
      setPreparing(false);
      requestLock.current = false;
      setBusy(false);
    }
  }

  const hasContext = current?.contextEnabled;
  const draftStep = draft?.step === 'context' && !hasContext ? 'how' : draft?.step;
  const step = current?.completed ? 'done' : current?.personalizedLabel ? 'intent' : onHome ? null : draftStep;
  const steps = hasContext ? contextSteps : surveySteps;
  useEffect(() => {
    window.scrollTo(0, 0);
    heading.current?.focus({ preventScroll: true });
  }, [step, preparing]);
  useEffect(() => {
    const retry = () => {
      if (requestLock.current) return;
      if (local.current?.inFlight || local.current?.pending) saveInBackground();
    };
    window.addEventListener('online', retry);
    return () => window.removeEventListener('online', retry);
  }, []);
  useEffect(() => {
    if (!step?.startsWith('view') && !step?.startsWith('rate')) return;
    const letter = step.at(-1);
    const key = step.startsWith('view') ? 'view_started' : 'rating_started';
    const previous = local.current.draft;
    if (!previous.timings[letter][key]) showDraft({
      ...previous, timings: { ...previous.timings, [letter]: { ...previous.timings[letter], [key]: Date.now() } },
    });
  }, [step]);

  const set = (key, value) => {
    setError('');
    showDraft({ ...local.current.draft, [key]: value });
  };
  function move(destination, changes = {}) {
    if (requestLock.current || local.current.draft.step !== draft.step) return;
    setError('');
    queueDraft({ ...local.current.draft, ...changes, step: destination });
  }
  function withTiming(letter, key) {
    return { timings: { ...draft.timings, [letter]: { ...draft.timings[letter], [key]: Date.now() } } };
  }
  function prepare(value) {
    const record = local.current;
    perform('prepare', { draft: { ...record.draft, profile: record.pendingProfile ?? record.draft.profile },
      context: value }, false,
    !current.presentations.length && !record.preparationShown);
  }

  function back() {
    if (step === 'consent') {
      setAgreed(false);
      setOnHome(true);
    }
    else if (steps.indexOf(step) > 0) move(steps[steps.indexOf(step) - 1]);
  }

  function leavePreparation() {
    preparationBack.current = step;
    setPreparing(false);
    skipPreparationDelay.current?.();
  }

  useEffect(() => {
    if (!step || step === 'done') return;
    if (!history.state?.surveyNavigation) history.pushState({ surveyNavigation: true }, '');
    const onPop = () => {
      history.pushState({ surveyNavigation: true }, '');
      if (preparing) leavePreparation();
      else if (!requestLock.current) back();
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  });

  if (onHome || !current || !draft) return <Home start={() => {
    if (current) {
      setAgreed(false);
      setOnHome(false);
    }
    else perform('start', {}, true);
  }} busy={busy} error={error || saveError} />;
  if (preparing) return <Preparation back={leavePreparation} />;
  if (step === 'done') return <main className="screen finished">
    <DevelopmentReset mode={current.mode} busy={busy} />
    <header className="brand">{homeCopy.brand}</header>
    <section className="completion-message">
      <span className="completion-check" aria-hidden="true" />
      <h1 className="question-title" ref={heading} tabIndex="-1">{completionCopy.title}</h1>
      <p>{completionCopy.saved}</p>
    </section>
  </main>;

  const index = steps.indexOf(step);
  const profileQuestion = profile.find(([key]) => key === step);
  const letter = step.at(-1);
  const isView = step.startsWith('view');
  const isRate = step.startsWith('rate');
  const item = current.presentations.find(p => p.explanation_label === letter);
  const disclosure = current.contextDisclosure;
  const configured = current.consentVersion === consentVersion &&
    (__SURVEY_VERSION__ !== '6' || current.mode === 'development' || Boolean(disclosure));
  const prepared = current.presentations.length > 0;
  const chosenProfile = pendingProfile ?? draft.profile;
  const profileChanged = profile.some(([key]) => chosenProfile[key] !== draft.profile[key]);
  const isIntent = step === 'intent';

  let contents, footer, headerTitle;
  const title = text => <h1 className="question-title" ref={heading} tabIndex="-1">{text}</h1>;
  const next = (handler, disabled = false, text = buttons.next) => <Button
    onClick={event => { if (event.detail <= 1) handler(); }} disabled={busy || disabled}>
    {busy ? buttons.saving : text}
  </Button>;

  if (step === 'consent') {
    contents = <>{title(consent.title)}
      {consent.introduction.map(text => <p key={text}>{text}</p>)}
      <section className="consent-details">
        <h2>{consent.detailsTitle}</h2>
        <ul>{consent.details.map(text => <li key={text}>{text}</li>)}
          {disclosure && <li>{consent.contextCollection}</li>}
        </ul>
      </section>
      {disclosure && <>
        <p>{consent.contextUse}</p>
        <p>{consent.contextRetention} · {disclosure.retention}</p>
        <p>{consent.contextAccess} · {disclosure.access}</p>
        <p>{consent.contextProvider} · {disclosure.provider_terms}</p>
      </>}
      {consent.closing.map(text => <p key={text}>{text}</p>)}
      {canResetDevelopmentSession(current.mode) &&
        <p className="notice">{consent.developmentNotice}{hasContext && consent.developmentContextSuffix}</p>}
      {!configured && <p role="alert">{canResetDevelopmentSession(current.mode)
        ? consent.versionMismatch : clientErrors.consentUnavailable}</p>}
      <label className={agreed ? 'choice agreement chosen' : 'choice agreement'}>
        <span>{consent.agreement}</span><input type="checkbox" checked={agreed} onChange={event => setAgreed(event.target.checked)} />
        <img alt="" width="17" height="17" src={agreed ? '/assets/radio-selected.svg' : '/assets/radio.svg'} />
      </label></>;
    footer = next(() => perform('consent', { consent: agreed, consentVersion }),
      !agreed || !configured, consent.continueLabel);
  } else if (profileQuestion) {
    const [key, text, options] = profileQuestion;
    contents = <>{title(text)}<p className="hint">{profileHint}</p>
      <Choices name={key} groupLabel={text} options={options} value={chosenProfile[key]} change={value => {
        const record = local.current;
        const selection = { ...(record.pendingProfile ?? record.draft.profile), [key]: value };
        if (prepared) {
          record.pendingProfile = selection;
          setPendingProfile(selection);
          cache();
        }
        else set('profile', selection);
      }} /></>;
    footer = next(() => key === 'how' && !hasContext ? prepare('') : move(steps[index + 1]), !chosenProfile[key]);
  } else if (step === 'context' && hasContext) {
    contents = <>{title(contextCopy.title)}
      <p className="hint">{contextCopy.hint}</p>
      {context === null && current.contextUsed && <p className="hint">{profileChanged ? contextCopy.reenter : contextCopy.kept}</p>}
      <textarea aria-label={contextCopy.inputLabel} maxLength="500" value={context ?? ''} onChange={event => setContext(event.target.value)}
        placeholder={contextCopy.placeholder} />
      <Button outline disabled={busy} onClick={() => prepare('')}>{buttons.skip}</Button></>;
    footer = next(() => prepare(context), prepared
      ? profileChanged && current.contextUsed && context === null
      : !context?.trim());
  } else if (isView) {
    headerTitle = labels[letter];
    contents = <Artwork item={item} />;
    footer = next(() => move(`rate${letter}`, withTiming(letter, 'view_ended')), !item);
  } else if (isRate) {
    headerTitle = `${labels[letter]}${ratingCopy.titleSuffix}`;
    contents = <><Replay items={[item]} />
      {ratings.map(([key, text]) => <Question text={text} key={key}>
        <Scale name={key} groupLabel={text} value={draft.ratings[letter][key]} change={value => set('ratings', {
          ...draft.ratings, [letter]: { ...draft.ratings[letter], [key]: value },
        })} />
      </Question>)}</>;
    footer = next(() => move(letter === 'A' ? 'viewB' : 'final', withTiming(letter, 'rating_ended')),
      ratings.some(([key]) => !draft.ratings[letter][key]));
  } else if (isIntent) {
    const personalizedLabel = labels[current.personalizedLabel];
    const question = serviceIntentCopy.question(personalizedLabel);
    headerTitle = serviceIntentCopy.title;
    contents = <><p>{serviceIntentCopy.introduction(personalizedLabel)}</p>
      <Question text={question}>
        <Scale name="INT1" groupLabel={question} value={serviceIntent}
          change={value => {
            setError('');
            local.current.serviceIntent = value;
            setServiceIntent(value);
            cache();
          }} />
      </Question></>;
    footer = next(() => perform('finish', { serviceIntent: local.current.serviceIntent }), !serviceIntent, buttons.submit);
  } else {
    const whyText = draft.preferred === 'similar' ? finalCopy.similarReason : finalCopy.preferenceReason;
    headerTitle = finalCopy.title;
    contents = <><Replay items={current.presentations} />
      <Question text={finalCopy.question}>
        <Choices name="preferred" groupLabel={finalCopy.groupLabel} options={[['A', labels.A], ['B', labels.B], ['similar', finalCopy.similar]]} value={draft.preferred} change={value => set('preferred', value)} />
      </Question>
      <Question text={<label htmlFor="preference-reason">{whyText} <span className="optional">{finalCopy.optional}</span></label>}>
        <textarea id="preference-reason" placeholder={finalCopy.placeholder} value={draft.reason} maxLength="2000" onChange={event => set('reason', event.target.value)} />
      </Question></>;
    footer = next(() => perform('reveal', { draft: local.current.draft }), !draft.preferred);
  }

  return <main className={isView ? 'screen viewing' : profileQuestion ? 'screen personalization'
    : step === 'consent' ? 'screen consent-screen' : 'screen'}>
    {!headerTitle && <DevelopmentReset mode={current.mode} busy={busy} />}
    <header className={headerTitle ? 'top titled' : 'top'}>
      {!isIntent && <button aria-label={buttons.previousScreen} type="button" className="back" disabled={busy} onClick={back}><img width="44" height="44" src="/assets/back.svg" alt="" /></button>}
      {headerTitle && <h1 className="screen-title" ref={heading} tabIndex="-1">{headerTitle}</h1>}
      {headerTitle && <DevelopmentReset mode={current.mode} busy={busy} />}
    </header>
    <div className="content" aria-busy={busy} inert={busy}>{contents}
      {(error || saveError) && <p role="alert" className="error">{error || saveError}</p>}
      {saveError === clientErrors.draftPending && <Button outline onClick={saveInBackground}>{clientErrors.retrySave}</Button>}
      {(conflict || saveError === clientErrors.draftConflict) && <Button outline onClick={() => {
        if (!saveError || window.confirm(clientErrors.discardDraft)) perform('start');
      }}>{buttons.restore}</Button>}
    </div>
    <footer className="bottom">{!isIntent && !isView && !['consent', 'why'].includes(step) && <Button outline onClick={back} disabled={busy}>{buttons.previous}</Button>}{footer}</footer>
  </main>;
}

document.title = homeCopy.tabTitle;
createRoot(document.getElementById('root')).render(<App />);
