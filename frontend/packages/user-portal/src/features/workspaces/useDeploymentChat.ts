import { useCallback, useEffect, useRef, useState } from 'react';
import { getAuthUserId, getBaseUrl } from '@a2tw/api-client';

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  /** Client-assigned timestamp for ordering; set on append. */
  ts: number;
}

interface PersistedChat {
  session_id: string;
  messages: ChatMessage[];
}

const HISTORY_KEY = (deploymentId: string) => `a2tw-chat:${deploymentId}`;

function loadHistory(deploymentId: string): PersistedChat {
  if (typeof window === 'undefined') return { session_id: '', messages: [] };
  try {
    const raw = window.localStorage.getItem(HISTORY_KEY(deploymentId));
    if (raw) return JSON.parse(raw) as PersistedChat;
  } catch {
    // fall through to empty
  }
  return { session_id: '', messages: [] };
}

function saveHistory(deploymentId: string, state: PersistedChat): void {
  if (typeof window === 'undefined') return;
  // Cap at the last 100 messages. Long sessions (hundreds of messages
  // at ~500 bytes each) hit the 5MB localStorage quota and setItem
  // starts throwing silently — losing the most recent messages on
  // reload. Server-side persistence is F-2 follow-up.
  const capped: PersistedChat = {
    session_id: state.session_id,
    messages: state.messages.length > 100 ? state.messages.slice(-100) : state.messages,
  };
  try {
    window.localStorage.setItem(HISTORY_KEY(deploymentId), JSON.stringify(capped));
  } catch {
    // quota exceeded even after cap — in-memory state still correct
  }
}

/** Return the assistant text for a single SSE frame. Empty string = no text in this frame. */
function parseSseChunk(frame: string): { text: string; isStreamError: boolean; errorMsg?: string } {
  // AgentCore's BedrockAgentCoreApp frames each yielded dict as
  // `data: <json>\n\n`. A named `event: stream_error` frame carries
  // `{error: string}`. Note: Task 9 deliberately names the error frame
  // `stream_error`, not `error`, to avoid EventSource's built-in
  // `error` event. Keep this exact string.
  // Normalize CRLF → LF so splits don't leave trailing \r; SSE allows both.
  const lines = frame.replace(/\r\n/g, '\n').split('\n');
  let eventName = '';
  const dataLines: string[] = [];
  for (const line of lines) {
    if (line.startsWith(':')) continue; // SSE comment (e.g., keep-alive)
    if (line.startsWith('event: ')) eventName = line.slice(7).trim();
    else if (line.startsWith('data: ')) dataLines.push(line.slice(6));
  }
  const data = dataLines.join('\n'); // spec: multi-line data concatenates with \n
  if (!data || data === '[DONE]') return { text: '', isStreamError: false };

  if (eventName === 'stream_error') {
    try {
      const obj = JSON.parse(data);
      return { text: '', isStreamError: true, errorMsg: String(obj?.error ?? data) };
    } catch {
      return { text: '', isStreamError: true, errorMsg: data };
    }
  }

  // Default event: extract text if the model emits a Strands event
  // shape, else fall back to any top-level string we recognise.
  try {
    const obj = JSON.parse(data);
    if (typeof obj?.delta?.text === 'string') return { text: obj.delta.text, isStreamError: false };
    if (typeof obj?.output === 'string') return { text: obj.output, isStreamError: false };
    if (typeof obj?.message === 'string') return { text: obj.message, isStreamError: false };
    return { text: '', isStreamError: false };
  } catch {
    return { text: data, isStreamError: false };
  }
}

export interface UseDeploymentChatResult {
  messages: ChatMessage[];
  send: (input: string) => Promise<void>;
  clear: () => void;
  isStreaming: boolean;
  sessionId: string;
  error: string | null;
}

export function useDeploymentChat(deploymentId: string): UseDeploymentChatResult {
  const initial = loadHistory(deploymentId);
  const [messages, setMessages] = useState<ChatMessage[]>(initial.messages);
  const [sessionId, setSessionId] = useState<string>(initial.session_id);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const isStreamingRef = useRef(false);

  // Re-load whenever the deployment changes (selector flip).
  useEffect(() => {
    // If a stream for a previous deployment is still open, abort it.
    // Otherwise its setMessages closure will append chunks into the
    // newly-loaded messages state, polluting the other deployment's chat.
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    const loaded = loadHistory(deploymentId);
    setMessages(loaded.messages);
    setSessionId(loaded.session_id);
    setError(null);
    setIsStreaming(false);
  }, [deploymentId]);

  // Persist on change.
  useEffect(() => {
    saveHistory(deploymentId, { session_id: sessionId, messages });
  }, [deploymentId, sessionId, messages]);

  // Abort any in-flight stream on unmount.
  useEffect(() => {
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
        abortRef.current = null;
      }
    };
  }, []);

  const clear = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    isStreamingRef.current = false;
    setMessages([]);
    setSessionId('');
    setError(null);
    setIsStreaming(false);
    saveHistory(deploymentId, { session_id: '', messages: [] });
  }, [deploymentId]);

  const send = useCallback(
    async (input: string) => {
      if (!input.trim() || isStreamingRef.current) return;
      isStreamingRef.current = true;
      setError(null);
      setIsStreaming(true);

      const userMsg: ChatMessage = { role: 'user', content: input, ts: Date.now() };
      const assistantMsg: ChatMessage = { role: 'assistant', content: '', ts: Date.now() };
      setMessages((prev) => [...prev, userMsg, assistantMsg]);

      const controller = new AbortController();
      abortRef.current = controller;

      const sid =
        sessionId ||
        `a2tw-${deploymentId.slice(0, 8)}-${Math.random().toString(16).slice(2, 10)}`;
      if (!sessionId) setSessionId(sid);

      try {
        // Match apiClient's auth convention: X-Dev-User-Id header injected
        // by the axios request interceptor. fetch lets us set the header
        // directly (unlike EventSource), so we don't need the
        // x_dev_user_id query-param fallback used by useDeploymentEvents.
        const headers: Record<string, string> = {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream',
        };
        const userId = getAuthUserId();
        if (userId) headers['X-Dev-User-Id'] = userId;

        const base = getBaseUrl();
        const resp = await fetch(
          `${base}/api/v1/deployments/${deploymentId}/invoke-stream`,
          {
            method: 'POST',
            headers,
            credentials: 'include',
            body: JSON.stringify({ input, session_id: sid }),
            signal: controller.signal,
          },
        );
        if (!resp.ok || !resp.body) {
          throw new Error(`HTTP ${resp.status}`);
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';
        // SSE frames end with a blank line (\n\n). Accumulate chunks,
        // split on the frame terminator, parse one frame at a time,
        // append text / surface stream_error.
        // eslint-disable-next-line no-constant-condition
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          while (true) {
            const lf = buffer.indexOf('\n\n');
            const crlf = buffer.indexOf('\r\n\r\n');
            let boundary: number;
            let termLen: number;
            if (lf === -1 && crlf === -1) break;
            if (lf === -1) { boundary = crlf; termLen = 4; }
            else if (crlf === -1) { boundary = lf; termLen = 2; }
            else if (crlf < lf) { boundary = crlf; termLen = 4; }
            else { boundary = lf; termLen = 2; }
            const frame = buffer.slice(0, boundary);
            buffer = buffer.slice(boundary + termLen);
            const { text, isStreamError, errorMsg } = parseSseChunk(frame);
            if (isStreamError) {
              setError(errorMsg ?? 'Stream error');
              continue;
            }
            if (!text) continue;
            setMessages((prev) => {
              const copy = prev.slice();
              const last = copy[copy.length - 1];
              if (last && last.role === 'assistant') {
                copy[copy.length - 1] = { ...last, content: last.content + text };
              }
              return copy;
            });
          }
        }
      } catch (e: unknown) {
        // Ignore abort-triggered errors (unmount / deployment switch).
        if (e instanceof DOMException && e.name === 'AbortError') return;
        const msg = e instanceof Error ? e.message : String(e);
        setError(msg);
      } finally {
        isStreamingRef.current = false;
        setIsStreaming(false);
        abortRef.current = null;
      }
    },
    [deploymentId, sessionId],
  );

  return { messages, send, clear, isStreaming, sessionId, error };
}
