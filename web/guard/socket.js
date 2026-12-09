// socket.js — WebSocket to /ws?role=marshal&s=CODE, auto-reconnect 1.5 s, ping every 2 s.
// Same transport behaviour as web/marshal.html.

export function makeSocket(sid, { onMessage, onOpen, onClose }) {
  let ws = null;
  let closedByUs = false;

  function send(m) {
    if (ws && ws.readyState === 1) ws.send(JSON.stringify(m));
  }

  function ping() {
    send({ type: "ping", t0: performance.now() });
    setTimeout(ping, 2000);
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws?role=marshal&s=${sid}`);
    ws.onopen = () => { if (onOpen) onOpen(); ping(); };
    ws.onclose = () => {
      if (onClose) onClose();
      if (!closedByUs) setTimeout(connect, 1500);
    };
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (onMessage) onMessage(m, send);
    };
  }

  connect();

  return { send, close: () => { closedByUs = true; if (ws) ws.close(); } };
}
