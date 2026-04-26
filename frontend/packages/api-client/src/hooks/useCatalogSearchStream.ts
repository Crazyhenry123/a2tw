import { useEffect, useRef, useState } from 'react';
import { getAuthUserId, getBaseUrl } from '../client';

/**
 * Shared EventSource hook for the tiered catalog search-stream endpoints.
 *
 * Debounces input at 300ms, opens the stream only when `enabled` is true
 * AND the query has at least 2 chars, accumulates items from `cached` +
 * `source` events, and closes on `done` or unmount.
 *
 * The endpoint must accept a `q` query string and stream `text/event-stream`
 * events named `cached` | `source` | `done`, where each event's `data` JSON
 * has `{items: [...]}`.
 *
 * EventSource cannot set custom headers, so the authenticated user id is
 * appended as an `x_dev_user_id` query param (consumed by
 * `resolve_user_from_headers` in a2tw_common).
 */
export type StreamItem = { id: string };

export interface UseCatalogSearchStreamResult<T> {
  items: T[];
  isStreaming: boolean;
  error: string | null;
}

export function useCatalogSearchStream<T extends StreamItem = StreamItem>(
  endpoint: string,
  query: string,
  enabled: boolean,
  minQueryLength = 2,
  debounceMs = 300,
): UseCatalogSearchStreamResult<T> {
  const [debounced, setDebounced] = useState('');
  const [items, setItems] = useState<T[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    const id = setTimeout(() => setDebounced(query), debounceMs);
    return () => clearTimeout(id);
  }, [query, debounceMs]);

  useEffect(() => {
    // Close any existing stream before we decide to open a new one.
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    setItems([]);
    setError(null);

    if (!enabled || debounced.trim().length < minQueryLength) {
      setIsStreaming(false);
      return;
    }

    const base = getBaseUrl();
    const userId = getAuthUserId() ?? '';
    // Endpoint may be absolute or relative — if relative, prepend base URL
    // so the EventSource targets the same API host as apiClient.
    const absEndpoint = /^https?:\/\//.test(endpoint) ? endpoint : `${base}${endpoint}`;
    const url =
      `${absEndpoint}?q=${encodeURIComponent(debounced.trim())}` +
      (userId ? `&x_dev_user_id=${encodeURIComponent(userId)}` : '');
    setIsStreaming(true);
    const es = new EventSource(url, { withCredentials: true });
    esRef.current = es;

    const seen = new Set<string>();

    const appendItems = (payload: unknown) => {
      if (!payload || typeof payload !== 'object') return;
      const list = (payload as { items?: T[] }).items;
      if (!Array.isArray(list)) return;
      setItems((prev: T[]) => {
        const merged = [...prev];
        for (const it of list) {
          const key = (it as { id?: string }).id;
          if (!key || seen.has(key)) continue;
          seen.add(key);
          merged.push(it);
        }
        return merged;
      });
    };

    const onCached = (evt: MessageEvent) => appendItems(safeJson(evt.data));
    const onSource = (evt: MessageEvent) => appendItems(safeJson(evt.data));
    const onDone = () => {
      setIsStreaming(false);
      es.close();
      esRef.current = null;
    };
    const onError = () => {
      setError('Stream connection lost');
      setIsStreaming(false);
      es.close();
      esRef.current = null;
    };

    es.addEventListener('cached', onCached);
    es.addEventListener('source', onSource);
    es.addEventListener('done', onDone);
    es.addEventListener('error', onError);

    return () => {
      es.removeEventListener('cached', onCached);
      es.removeEventListener('source', onSource);
      es.removeEventListener('done', onDone);
      es.removeEventListener('error', onError);
      es.close();
      esRef.current = null;
    };
  }, [endpoint, debounced, enabled, minQueryLength]);

  return { items, isStreaming, error };
}

function safeJson(raw: string): unknown {
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}
