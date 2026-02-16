import { useEffect, useRef, useState, useCallback } from 'react';

export interface WSData {
  type: string;
  timestamp: number;
  metrics: Record<string, { value: number; timestamp: number; source: string }>;
  topics: Array<{
    name: string;
    msg_type: string;
    frequency: number;
    message_count: number;
    last_received: number;
  }>;
  blackbox: {
    buffer_duration: number;
    post_duration: number;
    buffer_messages: number;
    buffer_time_span: number;
    recording_post: boolean;
    total_messages_buffered: number;
    total_incidents_saved: number;
    output_dir: string;
  };
}

export function useWebSocket() {
  const [data, setData] = useState<WSData | null>(null);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<number>(0);

  const connect = useCallback(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    const ws = new WebSocket(wsUrl);

    ws.onopen = () => setConnected(true);
    ws.onclose = () => {
      setConnected(false);
      reconnectRef.current = window.setTimeout(connect, 2000);
    };
    ws.onmessage = (event) => {
      try {
        setData(JSON.parse(event.data));
      } catch {}
    };
    ws.onerror = () => ws.close();

    wsRef.current = ws;
  }, []);

  useEffect(() => {
    connect();
    return () => {
      clearTimeout(reconnectRef.current);
      wsRef.current?.close();
    };
  }, [connect]);

  return { data, connected };
}
