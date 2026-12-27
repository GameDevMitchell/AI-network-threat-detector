/**
 * WebSocket client with automatic exponential backoff reconnect and REST control helper.
 */

import {
  applyFlows,
  applyHello,
  applyIncident,
  applyStatus,
  applyTick,
  setConnection,
} from "./store.js";

let socket = null;
let reconnectTimer = null;
let backoffMs = 500;
let closedManually = false;

function wsUrl() {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws`;
}

export function connectWire() {
  closedManually = false;
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
    return;
  }

  try {
    socket = new WebSocket(wsUrl());
  } catch {
    scheduleReconnect();
    return;
  }

  socket.addEventListener("open", () => {
    backoffMs = 500;
    setConnection(true);
  });

  socket.addEventListener("message", (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch {
      return;
    }
    switch (msg.type) {
      case "hello":
        applyHello(msg);
        break;
      case "status":
        applyStatus(msg);
        break;
      case "flows":
        applyFlows(msg);
        break;
      case "tick":
        applyTick(msg);
        break;
      case "incident":
        applyIncident(msg);
        break;
      default:
        break;
    }
  });

  socket.addEventListener("close", () => {
    setConnection(false);
    socket = null;
    if (!closedManually) {
      scheduleReconnect();
    }
  });

  socket.addEventListener("error", () => {
    setConnection(false);
    if (socket) {
      try {
        socket.close();
      } catch {
        // Ignore close error during reconnect cleanup.
      }
    }
  });
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  const delay = backoffMs;
  backoffMs = Math.min(5000, Math.round(backoffMs * 1.6));
  reconnectTimer = window.setTimeout(() => {
    reconnectTimer = null;
    connectWire();
  }, delay);
}

export async function sendControl(action, value = null) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: "control", action, value }));
    return { ok: true, action, value };
  }
  const resp = await fetch("/api/control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, value }),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(err.detail || "Control failed");
  }
  const status = await resp.json();
  applyStatus(status);
  return status;
}
