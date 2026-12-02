// Helpers for rendering grounded answers. Citation metadata always comes from the backend; the answer text
// only contains markers like [S2], which are turned into links to the matching backend citation.

export const ABSTAIN_MARKER = 'INSUFFICIENT_CONTEXT';

const MARKER_GROUP = /\[(S\d+(?:\s*[,;]\s*S?\d+)*)\]/g;

// Replace [S1] / [S1, S3] with markdown links "[S1](#cite-1)" outside code spans and fences.
export function linkifyMarkers(text, citationCount) {
  if (!text) return '';
  const parts = text.split(/(```[\s\S]*?```|`[^`\n]*`)/g);
  return parts
    .map((part, i) => {
      if (i % 2 === 1) return part; // code
      return part.replace(MARKER_GROUP, (_m, group) => group
        .split(/[,;]/)
        .map((p) => parseInt(p.replace(/\D/g, ''), 10))
        .filter((n, j, all) => !Number.isNaN(n) && all.indexOf(n) === j)
        .map((n) => `[S${n}](#cite-${n <= citationCount ? n : `invalid-${n}`})`)
        .join(' '))
        // models sometimes repeat a marker ("[S2][S2]" / "[S2] [S2]"): render one chip, not two identical ones
        .replace(/(\[S\d+\]\(#cite-[^)]+\))(?:\s*\1)+/g, '$1');
    })
    .join('');
}

export function splitAbstention(text) {
  const t = (text || '').trimStart();
  if (!t.startsWith(ABSTAIN_MARKER)) return { abstained: false, body: text || '' };
  return { abstained: true, body: t.slice(ABSTAIN_MARKER.length).replace(/^\s*:\s*/, '') };
}

export function citationLabel(c) {
  const range = c.start_line === c.end_line ? `L${c.start_line}` : `L${c.start_line}-${c.end_line}`;
  return `${c.file_path}:${range}`;
}

export function partitionCitations(citations = [], validation) {
  if (!validation || !Array.isArray(validation.cited)) return { cited: citations, other: [] };
  const set = new Set(validation.cited);
  return {
    cited: citations.filter((c) => set.has(c.index)),
    other: citations.filter((c) => !set.has(c.index)),
  };
}

export function validationWarnings(validation) {
  if (!validation) return [];
  const w = [];
  if (validation.invalid_markers?.length) {
    w.push(`The answer referenced ${validation.invalid_markers.join(', ')}, which ${validation.invalid_markers.length > 1 ? 'are' : 'is'} not a retrieved source; treat ${validation.invalid_markers.length > 1 ? 'those claims' : 'that claim'} as unverified.`);
  }
  if (validation.unverified_paths?.length) {
    w.push(`Mentions paths that are not in the index: ${validation.unverified_paths.map((p) => `\`${p}\``).join(', ')}.`);
  }
  if (validation.uncited) w.push('This answer cites no sources, so none of it is verified against the code.');
  return w;
}
