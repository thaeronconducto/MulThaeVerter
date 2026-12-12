export function watchQueue(
  receive: (data: string) => void,
  offline: () => void,
) {
  let worker: SharedWorker | undefined;
  let events: EventSource | undefined;
  let closed = false;
  function direct() {
    if (events || closed) return;
    events = new EventSource("/api/events");
    events.onmessage = (event) => receive(event.data);
    events.onerror = offline;
  }
  try {
    worker = new SharedWorker(new URL("./queue.shared.ts", import.meta.url), {
      type: "module",
      name: "multthaeverter-queue",
    });
    worker.port.onmessage = ({ data }) =>
      data.kind === "snapshot" ? receive(data.data) : offline();
    worker.onerror = direct;
  } catch {
    direct();
  }
  return () => {
    closed = true;
    worker?.port.postMessage("close");
    worker?.port.close();
    events?.close();
  };
}
