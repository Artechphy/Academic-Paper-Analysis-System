import { apiV2, getStoredToken } from './v2';
import type {
  RealtimeConnectionState,
  WorkspaceRealtimeEvent,
  WorkspaceResyncEvent,
} from '../types/v2';

export interface WorkspaceStreamHandlers {
  onStateChange?: (state: RealtimeConnectionState) => void;
  onConnected?: (info: { workspace_id: string; heartbeat_seconds: number; ts: string }) => void;
  onEvent: (event: WorkspaceRealtimeEvent) => void;
  onResync: (event: WorkspaceResyncEvent) => void;
  onError?: (status: number, message: string) => void;
}

const TERMINAL_HTTP_STATUSES = new Set([401, 403, 404]);
const INITIAL_BACKOFF_MS = 1_000;
const MAX_BACKOFF_MS = 15_000;

interface ParsedSseFrame {
  id: string | null;
  event: string;
  data: string;
}

function parseSseBlock(block: string): ParsedSseFrame | null {
  const lines = block.split(/\r?\n/);
  let id: string | null = null;
  let event = 'message';
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(':')) {
      continue;
    }
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) {
      value = value.slice(1);
    }
    if (field === 'id' && !value.includes('\0')) {
      id = value;
    } else if (field === 'event') {
      event = value || 'message';
    } else if (field === 'data') {
      dataLines.push(value);
    }
  }

  if (dataLines.length === 0) {
    return null;
  }
  return { id, event, data: dataLines.join('\n') };
}

/**
 * Subscribe to a workspace's authenticated SSE stream via fetch + ReadableStream.
 * Never puts JWTs in URL query params; carries Last-Event-ID on automatic reconnects.
 */
export function subscribeWorkspaceEvents(
  workspaceId: string,
  handlers: WorkspaceStreamHandlers,
): () => void {
  let closed = false;
  let lastEventId: string | null = null;
  let backoffMs = INITIAL_BACKOFF_MS;
  let activeController: AbortController | null = null;
  let reconnectTimer: number | null = null;
  let watchdogTimer: number | null = null;
  let watchdogTimeoutMs = 35_000;

  const clearTimers = () => {
    if (reconnectTimer !== null) {
      window.clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (watchdogTimer !== null) {
      window.clearTimeout(watchdogTimer);
      watchdogTimer = null;
    }
  };

  const resetWatchdog = () => {
    if (watchdogTimer !== null) {
      window.clearTimeout(watchdogTimer);
    }
    if (closed) return;
    watchdogTimer = window.setTimeout(() => {
      activeController?.abort(new DOMException('SSE heartbeat timeout', 'TimeoutError'));
    }, watchdogTimeoutMs);
  };

  const scheduleReconnect = () => {
    if (closed) return;
    clearTimers();
    handlers.onStateChange?.('reconnecting');
    const jitter = Math.floor(Math.random() * 250);
    const delay = backoffMs + jitter;
    backoffMs = Math.min(backoffMs * 2, MAX_BACKOFF_MS);
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null;
      void connect();
    }, delay);
  };

  const dispatchFrame = (frame: ParsedSseFrame) => {
    if (frame.id) {
      lastEventId = frame.id;
    }
    let parsed: unknown;
    try {
      parsed = JSON.parse(frame.data);
    } catch {
      return;
    }
    if (!parsed || typeof parsed !== 'object') return;

    if (frame.event === 'connected') {
      const info = parsed as { workspace_id: string; heartbeat_seconds?: number; ts: string };
      if (typeof info.heartbeat_seconds === 'number' && info.heartbeat_seconds > 0) {
        watchdogTimeoutMs = (info.heartbeat_seconds * 2 + 5) * 1000;
        resetWatchdog();
      }
      backoffMs = INITIAL_BACKOFF_MS;
      handlers.onStateChange?.('live');
      handlers.onConnected?.({
        workspace_id: info.workspace_id,
        heartbeat_seconds: info.heartbeat_seconds ?? 15,
        ts: info.ts,
      });
      return;
    }

    if (frame.event === 'workspace_event') {
      const payload = parsed as WorkspaceRealtimeEvent;
      if (typeof payload.event_id === 'string' && payload.event_id) {
        lastEventId = payload.event_id;
      }
      handlers.onEvent(payload);
      return;
    }

    if (frame.event === 'resync_required') {
      handlers.onResync(parsed as WorkspaceResyncEvent);
    }
  };

  const connect = async () => {
    if (closed) return;
    const token = getStoredToken();
    if (!token) {
      handlers.onStateChange?.('error');
      handlers.onError?.(401, '未登录或会话已失效');
      return;
    }

    const controller = new AbortController();
    activeController = controller;
    handlers.onStateChange?.(lastEventId ? 'reconnecting' : 'connecting');

    const headers = new Headers({
      Accept: 'text/event-stream',
      Authorization: `Bearer ${token}`,
    });
    if (lastEventId) {
      headers.set('Last-Event-ID', lastEventId);
    }

    try {
      resetWatchdog();
      const response = await fetch(apiV2.workspaceEventsUrl(workspaceId), {
        method: 'GET',
        headers,
        cache: 'no-store',
        signal: controller.signal,
      });

      if (!response.ok) {
        clearTimers();
        if (TERMINAL_HTTP_STATUSES.has(response.status)) {
          handlers.onStateChange?.('error');
          handlers.onError?.(response.status, `实时通道鉴权失败 (${response.status})`);
          return;
        }
        scheduleReconnect();
        return;
      }

      if (!response.body) {
        scheduleReconnect();
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      try {
        while (!closed) {
          const { done, value } = await reader.read();
          if (done) break;
          resetWatchdog();
          buffer += decoder.decode(value, { stream: true });

          let sepMatch = /\r?\n\r?\n/.exec(buffer);
          while (sepMatch) {
            const rawBlock = buffer.slice(0, sepMatch.index);
            buffer = buffer.slice(sepMatch.index + sepMatch[0].length);
            const frame = parseSseBlock(rawBlock);
            if (frame) {
              dispatchFrame(frame);
            }
            sepMatch = /\r?\n\r?\n/.exec(buffer);
          }
        }
        buffer += decoder.decode();
        if (!closed && buffer.trim()) {
          const trailing = parseSseBlock(buffer);
          if (trailing) dispatchFrame(trailing);
        }
      } finally {
        reader.releaseLock();
      }

      if (!closed) {
        scheduleReconnect();
      }
    } catch {
      if (closed) return;
      scheduleReconnect();
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
    }
  };

  const handleOnline = () => {
    if (closed) return;
    if (reconnectTimer !== null) {
      window.clearTimeout(reconnectTimer);
      reconnectTimer = null;
      backoffMs = INITIAL_BACKOFF_MS;
      void connect();
    }
  };

  window.addEventListener('online', handleOnline);
  void connect();

  return () => {
    closed = true;
    clearTimers();
    window.removeEventListener('online', handleOnline);
    activeController?.abort();
    activeController = null;
  };
}
