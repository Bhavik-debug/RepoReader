// Server-Sent Events over fetch (POST bodies are not possible with EventSource).
// Yields each `data: {...}` payload as a parsed object; malformed lines are skipped.
export async function* readSSE(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (const event of parseLines(lines)) yield event;
  }
  buffer += decoder.decode();
  for (const event of parseLines(buffer.split('\n'))) yield event;
}

export function parseLines(lines) {
  const out = [];
  for (const raw of lines) {
    const line = raw.trim();
    if (!line.startsWith('data:')) continue;
    try {
      out.push(JSON.parse(line.slice(5).trim()));
    } catch {
      // partial or non-JSON line: ignore
    }
  }
  return out;
}
