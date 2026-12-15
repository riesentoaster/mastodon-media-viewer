// Mastodon media viewer. Plain script, no dependencies: open index.html to run it.

// ---------- Filters ----------
// A filter is {type: 'tag' | 'account' | 'text', value}.

// Servers store #zürich as "zurich", so hashtags are compared without accents.
function tagKey(name) {
  return name.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').normalize('NFC')
    .replace(/ß/g, 'ss').replace(/ø/g, 'o').replace(/æ/g, 'ae');
}

// Returns null if the input can't be understood.
function parseFilter(input, server) {
  const value = input.trim().toLowerCase().replace(/\s+/g, ' ');
  if (value.startsWith('#')) {
    return /^#[\p{L}\p{M}\p{N}_·]+$/u.test(value) ? { type: 'tag', value: value.slice(1) } : null;
  }
  if (value.startsWith('@')) {
    const [, user, domain = server] = value.match(/^@([\w.-]+)(?:@([\p{L}\p{N}.:-]+))?$/u) || [];
    return user ? { type: 'account', value: `${user}@${domain}` } : null;
  }
  return value ? { type: 'text', value } : null;
}

function filterLabel({ type, value }) {
  return type === 'tag' ? '#' + value : type === 'account' ? '@' + value : `"${value}"`;
}

function sameFilter(a, b) {
  return a.type === b.type && (a.type === 'tag' ? tagKey(a.value) === tagKey(b.value) : a.value === b.value);
}

// Servers leave the domain out for their own accounts.
function fullAcct(account, server) {
  return (account.acct.includes('@') ? account.acct : `${account.acct}@${server}`).toLowerCase();
}

function plainText(html) {
  const { body } = new DOMParser().parseFromString(html, 'text/html');
  body.querySelectorAll('script, style').forEach(e => e.remove());
  body.querySelectorAll('br').forEach(e => e.replaceWith('\n'));
  body.querySelectorAll('p').forEach(e => e.append('\n\n'));
  return body.textContent.replace(/\n{3,}/g, '\n\n').trim();
}

function stripTrailingTags(text) {
  return text.replace(/(?:(?:^|\s+)#[\p{L}\p{M}\p{N}_·]+)+\s*$/u, '');
}

function containsWords(text, words) {
  const escaped = words.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(`(?<![\\p{L}\\p{N}_])${escaped}(?![\\p{L}\\p{N}_])`, 'iu').test(text.replace(/\s+/g, ' '));
}

function isExcluded(post, excludes, server) {
  const text = [plainText(post.content), post.spoiler_text, ...post.media_attachments.map(m => m.description || '')].join('\n');
  return excludes.some(f =>
    f.type === 'tag' ? post.tags.some(t => tagKey(t.name) === tagKey(f.value))
      : f.type === 'account' ? fullAcct(post.account, server) === f.value
        : containsWords(text, f.value));
}

// ---------- Reading from the server ----------

class ApiError extends Error {
  constructor(kind, resetAt = null) {
    super(kind);
    this.kind = kind; // 'login' | 'limit' | 'network' | 'notfound' | 'http'
    this.resetAt = resetAt;
  }
}

async function api(server, path) {
  let response;
  try {
    response = await fetch(`https://${server}/api/v1/${path}`, { signal: AbortSignal.timeout(20000) });
    if (response.ok) return await response.json();
  } catch {
    throw new ApiError('network'); // unreachable, too slow, or not answering in JSON
  }
  if (response.status === 429) {
    const reset = new Date(response.headers.get('X-RateLimit-Reset') ?? NaN);
    throw new ApiError('limit', isNaN(reset) ? null : reset);
  }
  throw new ApiError([401, 403, 422].includes(response.status) ? 'login' : response.status === 404 ? 'notfound' : 'http');
}

const TAGS_PER_REQUEST = 5; // servers silently ignore more
const ENOUGH_POSTS = 10;
const MAX_ROUNDS = 5; // so broad excludes can't use up the request allowance

// Merges all sources into one list, newest first. Each source is paged separately, and a post is
// only taken once every source has been loaded at least that far back.
function createFeed(server, show, isAllowed) {
  const source = (filters, getPath) =>
    ({ label: filters.map(filterLabel).join(', '), getPath, buffer: [], maxId: '', done: false, error: null });
  const tags = show.filter(f => f.type === 'tag');
  const sources = show.filter(f => f.type === 'account').map(f => {
    let id;
    return source([f], async () => {
      id ??= (await api(server, 'accounts/lookup?acct=' + encodeURIComponent(f.value))).id;
      return `accounts/${id}/statuses?`;
    });
  });
  for (let i = 0; i < tags.length; i += TAGS_PER_REQUEST) {
    const group = tags.slice(i, i + TAGS_PER_REQUEST);
    const [first, ...others] = group.map(f => encodeURIComponent(f.value));
    sources.push(source(group, async () => `timelines/tag/${first}?${others.map(t => `any[]=${t}&`).join('')}`));
  }
  const seen = new Set();

  async function fetchPage(s) {
    try {
      const page = await api(server, await s.getPath() + 'only_media=true&limit=40' + (s.maxId && '&max_id=' + s.maxId));
      if (!Array.isArray(page)) throw new ApiError('network');
      s.buffer = page;
      s.done = !page.length;
      if (page.length) s.maxId = page.at(-1).id;
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      s.error = e;
    }
  }

  async function loadMore() {
    const posts = [], failed = [];
    const result = (status, error = null) => ({ posts, status, error, failed });
    let allowed = 0;
    for (let round = 0; round < MAX_ROUNDS; round++) {
      const empty = sources.filter(s => !s.done && !s.error && !s.buffer.length);
      await Promise.all(empty.map(fetchPage));
      const broken = empty.filter(s => s.error);
      // These affect everything, so wait instead of skipping ahead without the source.
      const blocked = broken.find(s => ['network', 'limit'].includes(s.error.kind));
      if (blocked) return result('error', blocked.error);
      failed.push(...broken.map(s => ({ label: s.label, error: s.error })));
      if (sources.length && sources.every(s => s.error)) return result('error', sources[0].error);

      const live = sources.filter(s => !s.done && !s.error);
      if (!live.length) return result('end');
      while (live.every(s => s.buffer.length)) {
        const newest = live.reduce((a, b) => (BigInt(b.buffer[0].id) > BigInt(a.buffer[0].id) ? b : a));
        const post = newest.buffer.shift();
        post.media_attachments = post.media_attachments.filter(m => ['image', 'gifv', 'video'].includes(m.type));
        if (seen.has(post.uri) || !post.media_attachments.length) continue;
        seen.add(post.uri);
        posts.push(post);
        if (isAllowed(post)) allowed++;
      }
      if (allowed >= ENOUGH_POSTS) return result('more');
    }
    return result(allowed ? 'more' : 'paused');
  }

  function retry() {
    sources.forEach(s => { s.error = null; });
    return loadMore();
  }
  return { loadMore, retry };
}
