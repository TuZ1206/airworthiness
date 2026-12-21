/* GitHub Pages transport. All paths are local snapshots, never a remote API. */
const staticCache = new Map();

function prefixPath(value, base = '', directoryRoutes = false) {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//')) return value;
  const boundary = value.search(/[?#]/);
  let path = boundary < 0 ? value : value.slice(0, boundary);
  const tail = boundary < 0 ? '' : value.slice(boundary);
  if (base && (path === base || path.startsWith(base + '/'))) path = path.slice(base.length) || '/';
  if (directoryRoutes && /^(?:\/chapters\/ch\d{2}|\/quality)$/.test(path)) path += '/';
  return base + path + tail;
}

function unprefixPath(path, base = '') {
  if (base && path !== base && !path.startsWith(base + '/')) return null;
  const result = base ? path.slice(base.length) : path;
  if (!result || result === '/index.html') return '/';
  return result.replace(/^(\/(?:chapters\/ch0[1-9]|quality)\/)index\.html$/, '$1');
}

function requestError(status, message) {
  const error = new Error(message);
  error.status = status;
  error.userMessage = message;
  return error;
}

function searchOptions(params) {
  const options = Object.fromEntries(['q', 'chapter', 'status', 'content_kind'].map(key => [key, (params.get(key) || '').trim()]));
  if (options.q.length > 200 || /[\x00-\x1f]/.test(options.q)) throw requestError(400, '关键词限 200 字，不能包含控制字符。');
  const choices = { chapter: /^(?:ch0[1-9])?$/, status: /^(?:effective|abolished|unknown)?$/,
    content_kind: /^(?:fulltext|extracted|excerpt|metadata)?$/ };
  for (const [key, pattern] of Object.entries(choices)) {
    if (!pattern.test(options[key])) throw requestError(400, `无效的筛选条件：${key}`);
  }
  for (const [key, fallback] of [['page', 1], ['page_size', 20]]) {
    const value = params.get(key);
    if (value !== null && !/^[+-]?\d+$/.test(value.trim())) throw requestError(400, '页码和每页条数必须为整数。');
    options[key] = Math.max(1, Math.min(Number.MAX_SAFE_INTEGER, value === null ? fallback : Number(value)));
  }
  options.page_size = Math.min(100, options.page_size);
  options.needle = options.q.replace(/\s/g, '').toLowerCase();
  return options;
}

function filterResources(rows, options) {
  return rows.filter(row => (!options.chapter || row.chapter_id === options.chapter) &&
    (!options.status || row.document_status === options.status) &&
    (!options.content_kind || row.content_kind === options.content_kind));
}

function statusRank(doc) {
  return doc.document_status === 'effective' ? 0 : doc.document_status === 'abolished' ? 2 : 1;
}

function searchResources(rows, entries, params) {
  const options = searchOptions(params);
  const index = new Map(entries.map(entry => [entry.source_id, entry]));
  let items = filterResources(rows, options);
  if (options.needle) {
    for (const item of items) {
      const entry = index.get(item.source_id);
      if (!entry || typeof entry.search_text !== 'string' || typeof entry.plain !== 'string') throw new Error('Incomplete search index');
    }
    items = items.filter(item => index.get(item.source_id).search_text.includes(options.needle));
  }
  items.sort((a, b) => statusRank(a) - statusRank(b) || (a.source_id < b.source_id ? -1 : a.source_id > b.source_id ? 1 : 0));
  const total = items.length;
  const pages = Math.max(1, Math.ceil(total / options.page_size));
  const page = Math.min(options.page, pages);
  items = items.slice((page - 1) * options.page_size, page * options.page_size).map(item => {
    if (!options.needle) return { ...item };
    const plain = index.get(item.source_id).plain;
    const position = plain.toLowerCase().indexOf(options.needle);
    const start = Math.max(0, position - 45);
    return { ...item, snippet: (start ? '…' : '') + plain.slice(start, start + 180) + (plain.length > start + 180 ? '…' : '') };
  });
  return { items, total, pages, page, page_size: options.page_size };
}

function checkAbort(signal) {
  if (signal?.aborted) throw new DOMException('Request aborted', 'AbortError');
}

async function snapshotJSON(path, signal) {
  checkAbort(signal);
  if (staticCache.has(path)) return staticCache.get(path);
  let data;
  // Pages serves .gz as a file. Some hosts transparently decode; check the bytes.
  if (typeof DecompressionStream === 'function') {
    try {
      const response = await fetch(path + '.gz', { signal });
      if (!response.ok) throw requestError(response.status, 'Compressed snapshot unavailable');
      const bytes = new Uint8Array(await response.arrayBuffer());
      data = bytes[0] === 0x1f && bytes[1] === 0x8b
        ? await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).json()
        : JSON.parse(new TextDecoder().decode(bytes));
    } catch (error) {
      checkAbort(signal);
      // Older browsers and missing compressed companions use the ordinary JSON.
    }
  }
  if (data === undefined) {
    const response = await fetch(path, { signal, headers: { Accept: 'application/json' } });
    if (!response.ok) throw requestError(response.status, '在线资料暂时无法下载，请重试。');
    data = await response.json();
  }
  checkAbort(signal);
  if (!data || typeof data !== 'object') throw new Error('Invalid snapshot');
  staticCache.set(path, data);
  return data;
}

// Match Python str.isspace and re.MULTILINE (only a newline starts a heading).
const spaces = /[\p{White_Space}\u001c-\u001f]+/gu;
const headings = /(^|\n)#{1,6}[\p{White_Space}\u001c-\u001f]+/gu;

async function packedEntries(candidates, base, signal, progress) {
  const packs = [...new Set(candidates.map(item => item.search_pack))];
  if (packs.some(id => typeof id !== 'string' || !/^[0-9a-f]{16}$/.test(id))) {
    throw new Error('Invalid search pack name');
  }
  const wanted = new Map(candidates.map(item => [item.source_id, item]));
  const seen = new Set(), entries = [];
  let cursor = 0;
  async function loadNext() {
    while (cursor < packs.length) {
      const id = packs[cursor++];
      const groups = await snapshotJSON(base + '/data/search/pack-' + id + '.json', signal);
      checkAbort(signal);
      if (!Array.isArray(groups)) throw new Error('Invalid search pack');
      for (const group of groups) {
        if (!Array.isArray(group?.ids) || typeof group.body !== 'string') throw new Error('Invalid body');
        const plain = group.body.replace(headings, '$1').replace(spaces, '');
        const text = group.body.replace(spaces, '');
        for (const sid of group.ids) {
          const item = wanted.get(sid);
          if (!item) continue;
          if (seen.has(sid) || item.search_pack !== id) throw new Error('Conflicting search pack member');
          seen.add(sid);
          const prefix = ((item.title || '') + (item.document_code || '')).replace(spaces, '');
          entries.push({ source_id: sid, search_text: (prefix + text).toLowerCase(), plain });
        }
      }
      progress(new Set(candidates.filter(item => !seen.has(item.source_id)).map(item => item.chapter_id)).size);
    }
  }
  await Promise.all(Array.from({ length: Math.min(packs.length, 5) }, loadNext));
  if (seen.size !== candidates.length) throw new Error('Incomplete search packs');
  return entries;
}

async function staticRequest(path, base, signal, onProgress) {
  checkAbort(signal);
  if (!/^(?:\/[A-Za-z0-9_-]+)*$/.test(base) || !path.startsWith('/api/')) throw requestError(404, '未找到资料。');
  const url = new URL(path, 'https://snapshot.invalid');
  const pathname = url.pathname;
  let file;
  if (pathname === '/api/overview') file = 'overview';
  else if (pathname === '/api/quality') file = 'quality';
  else if (/^\/api\/chapters\/ch0[1-9]$/.test(pathname)) file = pathname.slice(5);
  else if (/^\/api\/chapters\/ch0[1-9]\/knowledge-map$/.test(pathname)) {
    const chapterId = pathname.slice(14, 18);
    const chapter = await snapshotJSON(`${base}/data/chapters/${chapterId}.json`, signal);
    return chapter.knowledge_map || { chapter_id: chapterId, available: false, message: '章节知识导图暂未发布。' };
  }
  else if (pathname.startsWith('/api/knowledge-nodes/')) {
    const match = /^\/api\/knowledge-nodes\/(KM-CH(0[1-9])-N\d{3})$/.exec(pathname);
    if (!match) throw requestError(404, '未找到已审核的知识节点。');
    const [, nodeId, chapterNumber] = match;
    const chapterId = `ch${chapterNumber}`;
    const chapter = await snapshotJSON(`${base}/data/chapters/${chapterId}.json`, signal);
    const map = chapter.knowledge_map;
    const node = map?.nodes?.find(item => item.knowledge_node_id === nodeId);
    if (!map?.available || !node) throw requestError(404, '未找到已审核的知识节点。');
    return { node, relations: map.relations.filter(item => item.from_node_id === nodeId || item.to_node_id === nodeId),
      question_context: { chapter_id: chapterId, knowledge_node_id: nodeId, name: node.name,
        allowed_sources: node.source_refs } };
  }
  else if (/^\/api\/documents\/CH0[1-9]-S\d{3}$/.test(pathname)) file = pathname.slice(5);
  else if (pathname !== '/api/resources') throw requestError(404, '未找到资料。');
  if (file) return snapshotJSON(`${base}/data/${file}.json`, signal);

  const options = searchOptions(url.searchParams);
  const catalog = await snapshotJSON(`${base}/data/resources.json`, signal);
  if (!Array.isArray(catalog.items)) throw new Error('Invalid resource snapshot');
  const entries = [];
  if (options.needle) {
    const candidates = filterResources(catalog.items, options);
    const chapters = [...new Set(candidates.map(row => row.chapter_id))];
    // Preview only title/code matches. A failed shard must never yield a final total.
    const preview = candidates.filter(row =>
      [row.title, row.document_code].some(value => (value || '').replace(/\s/g, '').toLowerCase().includes(options.needle))
    ).sort((a, b) => statusRank(a) - statusRank(b)).slice(0, 5);
    onProgress?.({ preview, loaded: 0, total: chapters.length });
    if (candidates.some(item => Object.hasOwn(item, 'search_pack'))) {
      const packed = await packedEntries(candidates, base, signal, remaining => {
        onProgress?.({ preview, loaded: chapters.length - remaining, total: chapters.length });
      });
      return searchResources(catalog.items, packed, url.searchParams);
    }
    // A cached catalog from an older deployment still points to chapter snapshots.
    for (let i = 0; i < chapters.length; i += 3) {
      const shards = await Promise.all(chapters.slice(i, i + 3).map(chapter => {
        if (!/^ch0[1-9]$/.test(chapter)) throw new Error('Invalid search shard');
        return snapshotJSON(`${base}/data/search/${chapter}.json`, signal);
      }));
      for (const shard of shards) {
        if (!Array.isArray(shard)) throw new Error('Invalid search index');
        entries.push(...shard);
      }
      checkAbort(signal);
      onProgress?.({ preview, loaded: i + shards.length, total: chapters.length });
    }
  }
  return searchResources(catalog.items, entries, url.searchParams);
}

export { prefixPath, unprefixPath, searchResources, staticRequest, statusRank };
