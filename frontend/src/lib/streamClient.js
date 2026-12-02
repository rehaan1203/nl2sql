/**
 * Real-Time Server-Sent Events (SSE) Streaming Client for NL2SQL.
 *
 * Consumes chunked text/event-stream from POST /api/v1/query/stream,
 * parses JSON event payloads, filters keepalive ping comments,
 * and notifies React hooks in real-time.
 */

export const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api';

/**
 * Stream a natural language query with real-time neural milestone callbacks.
 *
 * @param {Object} options
 * @param {string} options.naturalLanguage - User question
 * @param {string} [options.currentTable] - Focused table name
 * @param {string} [options.sessionId] - Session ID
 * @param {number} [options.temperature=0.1] - Model temperature
 * @param {AbortSignal} [options.signal] - Abort controller signal
 * @param {Function} [options.onStart] - Callback when stream initializes
 * @param {Function} [options.onMilestone] - Callback on each CRAG neural milestone
 * @param {Function} [options.onResult] - Callback when final query results arrive
 * @param {Function} [options.onError] - Callback on error event or connection failure
 * @param {Function} [options.onDone] - Callback when stream completes
 * @returns {Promise<void>}
 */
export async function streamQuery({
  naturalLanguage,
  currentTable = null,
  sessionId = null,
  temperature = 0.1,
  signal = null,
  onStart = () => {},
  onMilestone = () => {},
  onResult = () => {},
  onError = () => {},
  onDone = () => {},
}) {
  const activeSessionId =
    sessionId ||
    (typeof window !== 'undefined' ? localStorage.getItem('nl2sql_session_id') : 'default_session') ||
    'default_session';

  const streamUrl = `${API_URL}/query/stream`;

  try {
    const response = await fetch(streamUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream',
        'X-Session-ID': activeSessionId,
      },
      body: JSON.stringify({
        natural_language: naturalLanguage,
        session_id: activeSessionId,
        current_table: currentTable,
        temperature,
      }),
      signal,
    });

    if (!response.ok) {
      let errorDetail = `Streaming request failed with status ${response.status}`;
      try {
        const errJson = await response.json();
        errorDetail = errJson.detail || errorDetail;
      } catch (_) {}
      throw new Error(errorDetail);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() || '';

      for (const block of blocks) {
        if (!block.trim()) continue;

        let eventType = 'message';
        let dataStr = '';

        for (const line of block.split('\n')) {
          if (line.startsWith(': ping') || line.startsWith(':')) {
            // Filter keepalive ping
            continue;
          }
          if (line.startsWith('event: ')) {
            eventType = line.substring(7).trim();
          } else if (line.startsWith('data: ')) {
            dataStr = line.substring(6).trim();
          }
        }

        if (!dataStr) continue;

        let parsedData = dataStr;
        try {
          parsedData = JSON.parse(dataStr);
        } catch (_) {}

        switch (eventType) {
          case 'start':
            onStart(parsedData);
            break;
          case 'milestone':
            onMilestone(parsedData);
            break;
          case 'result':
            onResult(parsedData);
            break;
          case 'error':
            onError(parsedData);
            break;
          case 'done':
            onDone(parsedData);
            break;
          default:
            break;
        }
      }
    }
  } catch (err) {
    if (err.name === 'AbortError') {
      onError({ phase: 'client', error: 'Query cancelled by user', recoverable: true });
    } else {
      onError({ phase: 'network', error: err.message || 'Stream connection error', recoverable: true });
    }
  }
}
