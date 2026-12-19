import { useEffect, useRef, useState } from "react";
import { WS_FACTORY_URL } from "../services/api";
import type { WsEnvelope } from "../types/factory";

export type WsConnectionState = "connecting" | "connected" | "reconnecting" | "disconnected";

interface UseFactoryWebSocketOptions {
  onMessage: (envelope: WsEnvelope) => void;
  enabled?: boolean;
}

export function useFactoryWebSocket({ onMessage, enabled = true }: UseFactoryWebSocketOptions) {
  const [connectionState, setConnectionState] = useState<WsConnectionState>("connecting");
  const [lastMessageAt, setLastMessageAt] = useState<string | null>(null);
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;

  useEffect(() => {
    if (!enabled) {
      setConnectionState("disconnected");
      return;
    }

    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;
    let attempt = 0;
    let unmounted = false;

    const clearTimers = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (pingTimer !== null) {
        window.clearInterval(pingTimer);
        pingTimer = null;
      }
    };

    const connect = () => {
      if (unmounted) return;
      setConnectionState(attempt === 0 ? "connecting" : "reconnecting");

      try {
        ws = new WebSocket(WS_FACTORY_URL);
      } catch {
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        if (unmounted) return;
        attempt = 0;
        setConnectionState("connected");
        pingTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 25000);
      };

      ws.onmessage = (event) => {
        if (unmounted) return;
        try {
          const parsed = JSON.parse(event.data) as WsEnvelope;
          if (parsed && parsed.event_type && parsed.event_type !== "pong") {
            setLastMessageAt(parsed.timestamp || new Date().toISOString());
            onMessageRef.current(parsed);
          }
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onerror = () => {
        // onclose handles backoff reconnection
      };

      ws.onclose = () => {
        clearTimers();
        if (unmounted) return;
        scheduleReconnect();
      };
    };

    const scheduleReconnect = () => {
      if (unmounted) return;
      attempt += 1;
      setConnectionState("reconnecting");
      const delayMs = Math.min(1000 * Math.pow(1.6, Math.min(attempt - 1, 5)), 10000);
      reconnectTimer = window.setTimeout(connect, delayMs);
    };

    connect();

    return () => {
      unmounted = true;
      clearTimers();
      if (ws && ws.readyState <= WebSocket.OPEN) {
        ws.close();
      }
    };
  }, [enabled]);

  return { connectionState, lastMessageAt };
}
