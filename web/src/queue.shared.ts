// Same-origin tabs share one EventSource. The browser owns this worker's lifetime.
const ports = new Set<MessagePort>();
let stream: EventSource | undefined;
let latest: string | undefined;
function broadcast(kind: string, data?: string) {
  for (const port of ports) port.postMessage({ kind, data });
}
(self as unknown as { onconnect: (ev: MessageEvent) => void }).onconnect = (
  ev,
) => {
  const port = ev.ports[0];
  ports.add(port);
  if (!stream) {
    stream = new EventSource("/api/events");
    stream.onmessage = (event) => {
      latest = event.data;
      broadcast("snapshot", latest);
    };
    stream.onerror = () => {
      latest = undefined;
      broadcast("offline");
    };
  }
  if (latest !== undefined)
    port.postMessage({ kind: "snapshot", data: latest });
  port.onmessage = () => {
    ports.delete(port);
    port.close();
    if (!ports.size) {
      stream?.close();
      stream = undefined;
      latest = undefined;
    }
  };
};
