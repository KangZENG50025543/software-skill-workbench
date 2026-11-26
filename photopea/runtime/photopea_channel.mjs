/**
 * Serialized Photopea Live Messaging channel.
 *
 * Photopea's ready and completion messages are both the uncorrelated string
 * "done" (https://www.photopea.com/api/live). A deadline therefore cannot end a
 * command: only its real completion, or destruction of its iframe session, can.
 * The owner must use a NEW iframe for every beginSession() and remove the old
 * iframe when replacing it. Reusing a WindowProxy is deliberately unsupported.
 */
export class PhotopeaChannelError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'PhotopeaChannelError';
    this.code = code;
  }
}

const fail = (code, message) => new PhotopeaChannelError(code, message);
function timeoutValue(value) {
  if (!Number.isFinite(value) || value <= 0) {
    throw fail('PHOTOPEA_INVALID_TIMEOUT', 'softTimeoutMs must be a positive finite number');
  }
  return value;
}

export class PhotopeaChannel {
  constructor({
    origin = 'https://www.photopea.com',
    softTimeoutMs = 120000,
    onEvent = () => {},
    allowFaultInjection = false,
    now = () => Date.now(),
    setTimer = (callback, milliseconds) => setTimeout(callback, milliseconds),
    clearTimer = timer => clearTimeout(timer),
    postMessage = (source, payload, targetOrigin) => source.postMessage(payload, targetOrigin),
  } = {}) {
    if (typeof origin !== 'string' || !origin || origin === '*') {
      throw fail('PHOTOPEA_INVALID_ORIGIN', 'An explicit Photopea origin is required');
    }
    this.origin = origin;
    this.softTimeoutMs = timeoutValue(softTimeoutMs);
    this._onEvent = onEvent;
    this._allowFaultInjection = allowFaultInjection === true;
    this._now = now;
    this._setTimer = setTimer;
    this._clearTimer = clearTimer;
    this._postMessage = postMessage;
    this._sources = new WeakSet();
    this._generation = 0;
    this._serial = 0;
    this._session = null;
    this._armedFault = null;
    this._disposed = false;
    this._lastEventError = null;
  }

  _emit(type, data = {}) {
    // Diagnostics must not strand a real command if the log UI fails.
    try { this._onEvent(type, data); }
    catch (error) { this._lastEventError = String(error); }
  }

  _active() {
    if (this._disposed) throw fail('PHOTOPEA_DISPOSED', 'Photopea channel has been disposed');
  }

  _commandInfo(session, pending) {
    return {
      session_id: session.id,
      command_id: pending.id,
      label: pending.label,
      elapsed_ms: this._now() - pending.startedAt,
      soft_timeout_ms: pending.softTimeoutMs,
      overdue: pending.overdue,
      messages_received: pending.messages.length,
    };
  }

  _retireSession(error) {
    const session = this._session;
    this._armedFault = null;
    if (!session) return;
    this._clearTimer(session.readyTimer);
    if (!session.ready) session.rejectReady(error);
    if (session.pending) {
      const pending = session.pending;
      this._clearTimer(pending.timer);
      session.pending = null;
      pending.reject(error);
    }
  }

  /** Establish the ready handshake for a newly created iframe. */
  beginSession({source, origin = this.origin} = {}) {
    this._active();
    if (!source || !['object', 'function'].includes(typeof source)) {
      throw fail('PHOTOPEA_INVALID_SOURCE', 'An iframe contentWindow is required');
    }
    if (origin !== this.origin) throw fail('PHOTOPEA_INVALID_ORIGIN', 'Session origin differs from the configured origin');
    if (this._sources.has(source)) {
      throw fail('PHOTOPEA_SESSION_SOURCE_REUSED', 'Create a new iframe; a reused WindowProxy cannot isolate late messages');
    }
    if (this._session) {
      const previous = this._session;
      const wasBusy = !!previous.pending;
      this._retireSession(fail('PHOTOPEA_SESSION_REPLACED', 'The Photopea iframe session was replaced'));
      this._emit('photopea_session_replaced', {session_id: previous.id, was_busy: wasBusy});
    }
    this._sources.add(source);
    const session = {
      id: ++this._generation, source, origin, ready: false, readyOverdue: false,
      startedAt: this._now(), pending: null, readyTimer: null,
    };
    session.readyPromise = new Promise((resolve, reject) => {
      session.resolveReady = resolve;
      session.rejectReady = reject;
    });
    this._session = session;
    session.readyTimer = this._setTimer(() => {
      if (this._session !== session || session.ready || this._disposed) return;
      session.readyOverdue = true;
      this._emit('photopea_ready_overdue', {session_id: session.id, elapsed_ms: this._now() - session.startedAt});
    }, this.softTimeoutMs);
    this._emit('photopea_session_started', {session_id: session.id, origin});
    return session.readyPromise;
  }

  waitReady() {
    this._active();
    if (!this._session) throw fail('PHOTOPEA_NO_SESSION', 'No Photopea iframe session has been established');
    return this._session.readyPromise;
  }

  /** Returns one promise for this dispatch; expiry never releases its slot. */
  send(payload, {label = 'command', softTimeoutMs} = {}) {
    this._active();
    const session = this._session;
    if (!session?.ready) throw fail('PHOTOPEA_NOT_READY', 'Photopea is not ready');
    if (session.pending) {
      this._emit('photopea_command_rejected_busy', {...this._commandInfo(session, session.pending), rejected_label: label});
      throw fail('PHOTOPEA_BUSY', 'A Photopea command is still awaiting its real completion');
    }
    if (typeof payload !== 'string' && !(payload instanceof ArrayBuffer)) {
      throw fail('PHOTOPEA_INVALID_PAYLOAD', 'Photopea accepts a script string or an ArrayBuffer');
    }
    if (typeof label !== 'string') throw fail('PHOTOPEA_INVALID_LABEL', 'Command label must be a string');
    const armed = this._armedFault;
    const holdDone = !!armed && (armed.label === null || armed.label === label);
    const duration = timeoutValue(holdDone ? armed.softTimeoutMs : (softTimeoutMs ?? this.softTimeoutMs));
    if (holdDone) this._armedFault = null;
    const pending = {
      id: `pp-${session.id}-${++this._serial}`, label, messages: [],
      startedAt: this._now(), softTimeoutMs: duration, overdue: false,
      holdDone, heldDone: null, timer: null,
    };
    pending.promise = new Promise((resolve, reject) => { pending.resolve = resolve; pending.reject = reject; });
    session.pending = pending;
    pending.timer = this._setTimer(() => {
      if (this._session !== session || session.pending !== pending || this._disposed) return;
      pending.overdue = true;
      this._emit('photopea_command_overdue', this._commandInfo(session, pending));
    }, duration);
    try {
      this._postMessage(session.source, payload, session.origin);
      this._emit('photopea_command_sent', {...this._commandInfo(session, pending), payload_kind: typeof payload === 'string' ? 'script' : 'binary'});
    } catch (error) {
      this._clearTimer(pending.timer);
      if (session.pending === pending) session.pending = null;
      this._emit('photopea_command_dispatch_failed', {...this._commandInfo(session, pending), error: String(error)});
      pending.reject(error);
    }
    return pending.promise;
  }

  _complete(session, pending) {
    if (this._session !== session || session.pending !== pending) return false;
    this._clearTimer(pending.timer);
    session.pending = null;
    this._emit('photopea_command_done', this._commandInfo(session, pending));
    pending.resolve(pending.messages.slice());
    return true;
  }

  /** Called by the owner's window message listener. Unrelated sources are ignored. */
  handleMessage(event) {
    const session = this._session;
    if (this._disposed || !session || event?.origin !== session.origin || event.source !== session.source) return false;
    if (event.data === 'done') {
      if (!session.ready) {
        session.ready = true;
        this._clearTimer(session.readyTimer);
        this._emit('photopea_ready', {session_id: session.id, elapsed_ms: this._now() - session.startedAt, overdue: session.readyOverdue});
        session.resolveReady({session_id: session.id});
        return true;
      }
      const pending = session.pending;
      if (!pending || pending.heldDone) return false;
      if (pending.holdDone) {
        pending.heldDone = {receivedAt: this._now()};
        this._emit('photopea_done_held', {...this._commandInfo(session, pending), received_at_ms: pending.heldDone.receivedAt});
        return true;
      }
      return this._complete(session, pending);
    }
    if (!session.pending || session.pending.heldDone) return false;
    session.pending.messages.push(event.data);
    return true;
  }

  /** Explicit development-only injection: retain one REAL completion message. */
  armHoldNextDone({label = null, softTimeoutMs = this.softTimeoutMs} = {}) {
    this._active();
    if (!this._allowFaultInjection) throw fail('PHOTOPEA_FAULT_DISABLED', 'Development fault injection is disabled');
    if (label !== null && typeof label !== 'string') throw fail('PHOTOPEA_INVALID_LABEL', 'Fault label must be a string or null');
    if (this._session?.pending || this._armedFault) throw fail('PHOTOPEA_BUSY', 'Arm the completion hold only while idle and unarmed');
    this._armedFault = {label, softTimeoutMs: timeoutValue(softTimeoutMs)};
    this._emit('photopea_fault_armed', {session_id: this._session?.id ?? null, label, soft_timeout_ms: softTimeoutMs});
    return this.snapshot();
  }

  /** Never synthesizes a completion: release succeeds only after a real done. */
  releaseHeldDone() {
    this._active();
    if (!this._allowFaultInjection) throw fail('PHOTOPEA_FAULT_DISABLED', 'Development fault injection is disabled');
    const session = this._session, pending = session?.pending;
    if (!pending?.heldDone) return {released: false};
    const result = {released: true, command_id: pending.id, label: pending.label};
    this._emit('photopea_done_released', {...this._commandInfo(session, pending), received_at_ms: pending.heldDone.receivedAt});
    this._complete(session, pending);
    return result;
  }

  snapshot() {
    const session = this._session, pending = session?.pending;
    return {
      session_id: session?.id ?? null,
      ready: !!session?.ready,
      ready_overdue: !!session?.readyOverdue,
      busy: !!pending,
      pending: pending ? {
        command_id: pending.id, label: pending.label, started_at_ms: pending.startedAt,
        elapsed_ms: this._now() - pending.startedAt, soft_timeout_ms: pending.softTimeoutMs,
        overdue: pending.overdue, messages_received: pending.messages.length, held_done: !!pending.heldDone,
      } : null,
      faults: {
        enabled: this._allowFaultInjection,
        armed: this._armedFault ? {label: this._armedFault.label, soft_timeout_ms: this._armedFault.softTimeoutMs} : null,
        held: pending?.heldDone ? {command_id: pending.id, label: pending.label, received_at_ms: pending.heldDone.receivedAt} : null,
      },
      disposed: this._disposed,
      last_event_error: this._lastEventError,
    };
  }

  dispose() {
    if (this._disposed) return;
    this._retireSession(fail('PHOTOPEA_DISPOSED', 'Photopea channel has been disposed'));
    this._disposed = true;
    const sessionId = this._session?.id ?? null;
    this._session = null;
    this._emit('photopea_disposed', {session_id: sessionId});
  }
}
