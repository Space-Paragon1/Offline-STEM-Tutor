// Incremental parser for Server-Sent Events.
//
// The browser's EventSource only supports GET, and asking a question is a POST,
// so the response body is read with fetch() and fed through this parser. Network
// chunks can split an event anywhere (even mid-line), so the parser buffers until
// it sees the blank line that ends each event.

export type SSEMessage = { event: string; data: string };

export class SSEParser {
  private buffer = "";

  /** Feed a chunk of text; returns every event completed by it. */
  push(chunk: string): SSEMessage[] {
    this.buffer += chunk.replace(/\r\n?/g, "\n");
    const messages: SSEMessage[] = [];
    let end: number;
    while ((end = this.buffer.indexOf("\n\n")) !== -1) {
      const block = this.buffer.slice(0, end);
      this.buffer = this.buffer.slice(end + 2);
      const message = parseBlock(block);
      if (message) messages.push(message);
    }
    return messages;
  }
}

function parseBlock(block: string): SSEMessage | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (!line || line.startsWith(":")) continue; // blank or comment
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  return data.length ? { event, data: data.join("\n") } : null;
}
