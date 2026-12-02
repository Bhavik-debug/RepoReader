// Client for the internal Python engine. Every call carries the shared X-Engine-Key and a timeout.
const axios = require('axios');

function createEngineClient({ baseURL, apiKey }) {
  const http = axios.create({
    baseURL,
    timeout: 15000,
    headers: apiKey ? { 'X-Engine-Key': apiKey } : {},
    validateStatus: () => true, // callers map statuses explicitly
  });

  const unreachable = () => ({ status: 503, data: { detail: `AI engine unreachable at ${baseURL}. Is it running?` } });

  async function call(method, url, opts = {}) {
    try {
      return await http.request({ method, url, ...opts });
    } catch (err) {
      return unreachable();
    }
  }

  return {
    baseURL,
    health: (probe) => call('get', '/health', { params: probe ? { probe: true } : undefined, timeout: probe ? 40000 : 5000 }),
    index: (body) => call('post', '/index-repo', { data: body }),
    status: (repoId) => call('get', `/repos/${encodeURIComponent(repoId)}/status`),
    remove: (repoId) => call('delete', `/repos/${encodeURIComponent(repoId)}`),
    file: (repoId, params) => call('get', `/repos/${encodeURIComponent(repoId)}/file`, { params }),
    architecture: (repoId) => call('get', `/repos/${encodeURIComponent(repoId)}/architecture`, { timeout: 30000 }),
    symbols: (repoId, params) => call('get', `/repos/${encodeURIComponent(repoId)}/symbols`, { params }),
    impact: (repoId, body) => call('post', `/repos/${encodeURIComponent(repoId)}/impact`, { data: body, timeout: 30000 }),
    // Streaming chat: returns the raw axios response (data is a Node stream) or throws.
    chatStream: (body, signal) => http.post('/chat/query', body, {
      responseType: 'stream', timeout: 0, signal, validateStatus: (s) => s < 600,
    }),
  };
}

module.exports = { createEngineClient };
