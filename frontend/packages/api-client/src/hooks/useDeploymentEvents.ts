/**
 * Deployment event stream hooks.
 *
 * `useDeploymentEvents(id)` subscribes to the SSE feed at
 *   GET /api/v1/deployments/:id/events/stream
 * and keeps a local array of events in state. It uses an EventSource
 * with auto-reconnect that replays from the last known sequence_num
 * so no events are lost across reconnects.
 *
 * `useDeploymentEventsFetch(id)` is a one-shot fetch for the initial
 * backlog (used on page load before the stream attaches).
 */

import { useEffect, useRef, useState, useCallback } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient, getBaseUrl, getAuthUserId } from '../client';

export type EventLevel = 'info' | 'warn' | 'error' | 'success';

export interface DeploymentEvent {
  sequence_num: number;
  step: string;
  substep: string | null;
  level: EventLevel;
  message: string;
  detail: Record<string, any>;
  created_at: string | null;
}

interface EventsResponse {
  events: DeploymentEvent[];
}

/** Backlog fetch — returns events with sequence_num > since. */
export function useDeploymentEventsFetch(deploymentId: string, since: number = 0) {
  return useQuery({
    queryKey: ['deployment-events', deploymentId, 'backlog', since],
    queryFn: () =>
      apiClient
        .get<EventsResponse>(`/api/v1/deployments/${deploymentId}/events`, {
          params: { since, limit: 500 },
        })
        .then((r) => r.data.events),
    enabled: !!deploymentId,
  });
}

interface UseDeploymentEventsOpts {
  /** Stop streaming once deployment is terminal (default true). */
  closeOnEnd?: boolean;
}

/**
 * Live event stream. Returns (events, connectionState, reconnect()).
 */
export function useDeploymentEvents(
  deploymentId: string | undefined,
  opts: UseDeploymentEventsOpts = {},
): {
  events: DeploymentEvent[];
  connected: boolean;
  terminalStatus: string | null;
  reconnect: () => void;
} {
  const [events, setEvents] = useState<DeploymentEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [terminalStatus, setTerminalStatus] = useState<string | null>(null);
  const lastSeqRef = useRef<number>(0);
  const esRef = useRef<EventSource | null>(null);
  const reconnectTimer = useRef<number | null>(null);
  const closeOnEnd = opts.closeOnEnd !== false;

  const connect = useCallback(() => {
    if (!deploymentId) return;
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }

    // EventSource doesn't support custom headers, so we pass the auth user
    // id as a query param — the dev-login middleware accepts it alongside
    // the X-Dev-User-Id header.
    const base = getBaseUrl();
    const userId = getAuthUserId() ?? '';
    const url =
      `${base}/api/v1/deployments/${deploymentId}/events/stream` +
      `?since=${lastSeqRef.current}` +
      (userId ? `&x_dev_user_id=${encodeURIComponent(userId)}` : '');

    const es = new EventSource(url, { withCredentials: true });
    esRef.current = es;

    es.onopen = () => setConnected(true);

    es.onmessage = (msg) => {
      try {
        const ev: DeploymentEvent = JSON.parse(msg.data);
        lastSeqRef.current = Math.max(lastSeqRef.current, ev.sequence_num);
        setEvents((prev) => [...prev, ev]);
      } catch {
        // Ignore malformed events
      }
    };

    es.addEventListener('end', (e: MessageEvent) => {
      try {
        const parsed = JSON.parse(e.data);
        setTerminalStatus(parsed.status || null);
      } catch {
        // ignore
      }
      setConnected(false);
      if (closeOnEnd) {
        es.close();
        esRef.current = null;
      }
    });

    es.onerror = () => {
      setConnected(false);
      es.close();
      esRef.current = null;
      // Exponential-ish backoff: retry after 2s unless we've hit terminal.
      if (!terminalStatus) {
        if (reconnectTimer.current) window.clearTimeout(reconnectTimer.current);
        reconnectTimer.current = window.setTimeout(() => connect(), 2000);
      }
    };
  }, [deploymentId, closeOnEnd, terminalStatus]);

  useEffect(() => {
    setEvents([]);
    lastSeqRef.current = 0;
    setTerminalStatus(null);
    connect();
    return () => {
      if (reconnectTimer.current) window.clearTimeout(reconnectTimer.current);
      if (esRef.current) esRef.current.close();
      esRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deploymentId]);

  return {
    events,
    connected,
    terminalStatus,
    reconnect: connect,
  };
}

/** POST /api/v1/deployments/:id/retry-from/:step */
export function useRetryFromStep() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ deploymentId, step }: { deploymentId: string; step: string }) =>
      apiClient
        .post(`/api/v1/deployments/${deploymentId}/retry-from/${step}`)
        .then((r) => r.data),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: ['deployments', vars.deploymentId] });
      qc.invalidateQueries({ queryKey: ['deployment-events', vars.deploymentId] });
    },
  });
}
