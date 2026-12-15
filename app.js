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

// ---------- Viewer ----------

const $ = id => document.getElementById(id);

let settings = { show: [], exclude: [], blur: true, server: 'mastodon.social' };

let activeFeed;
let posts = []; // everything loaded, including excluded posts
let shown = []; // the posts that aren't excluded
let current = 0; // index in shown; shown.length means the end panel
let lastSeen = null; // the post to return to when excludes change
let state = ''; // 'loading', or the status of the last load
let lastError = null;
const panels = new Map(); // post uri -> panel

// Text always goes in as plain text, never as HTML.
function el(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}

function chip(filter, onName, removeLabel, onRemove) {
  const label = filterLabel(filter);
  const name = onName
    ? el('button', { className: 'name', textContent: label, title: `Show ${label}`, onclick: onName })
    : el('span', { className: 'name', textContent: label });
  const title = `${removeLabel} ${label}`;
  return el('span', { className: 'chip' }, name, el('button', { className: 'remove', textContent: '×', title, ariaLabel: title, onclick: onRemove }));
}

function postChip(filter) {
  return chip(filter, () => showFilter(filter), 'Exclude', () => excludeFilter(filter));
}

function showFilter() {}
function excludeFilter() {}

function mediaElement(m) {
  const src = m.url || m.remote_url || m.preview_url;
  const alt = m.description || '';
  if (m.type === 'image') return el('img', { loading: 'lazy', src, alt, title: alt, draggable: false });
  return el('video', { preload: 'none', src, poster: m.preview_url || '', controls: true, playsInline: true, loop: m.type === 'gifv', title: alt });
}

function createPanel(post) {
  const media = post.media_attachments.map(mediaElement);
  const count = el('span', { className: 'count', hidden: media.length < 2 });
  const warning = el('div', { className: 'warning' }, el('strong', { textContent: post.spoiler_text || 'Sensitive media' }), 'Tap to reveal');
  const stage = el('div', { className: 'stage' }, el('div', { className: 'media' }, ...media), count, warning);

  const tags = new Map(post.tags.map(t => [tagKey(t.name), { type: 'tag', value: t.name.toLowerCase() }]));
  const original = el('a', { className: 'original', target: '_blank', rel: 'noopener', textContent: 'Open original' });
  if (/^https?:\/\//i.test(post.url || post.uri)) original.href = post.url || post.uri;
  const info = el('div', { className: 'info' },
    el('div', { className: 'chips' }, postChip({ type: 'account', value: fullAcct(post.account, settings.server) })),
    el('p', { className: 'spoiler', textContent: post.spoiler_text, hidden: !post.spoiler_text }),
    el('p', { className: 'text', textContent: stripTrailingTags(plainText(post.content)) }),
    el('div', { className: 'chips' }, ...[...tags.values()].map(postChip)),
    el('p', { className: 'meta' }, new Date(post.created_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }), ' · ', original));

  const node = el('article', { className: 'post' }, stage, info);
  node.classList.toggle('sensitive', post.sensitive);
  let photo = 0;
  const showPhoto = i => {
    photo = i;
    media.forEach((m, n) => { m.hidden = n !== i; if (n !== i) m.pause?.(); });
    count.textContent = `${i + 1} of ${media.length}`;
  };
  showPhoto(0);
  // Reveals the post or turns to another photo. Returns false if there's nothing left to do here.
  node.turn = direction => {
    if (node.matches('body.blur .sensitive:not(.revealed)')) node.classList.add('revealed');
    else if (media[photo + direction]) showPhoto(photo + direction);
    else return false;
    return true;
  };
  stage.onclick = e => {
    if (e.target.tagName === 'VIDEO') return;
    const box = stage.getBoundingClientRect();
    step(e.clientX < box.left + box.width * 0.3 ? -1 : 1);
  };
  return node;
}

function start() {
  activeFeed = createFeed(settings.server, settings.show, post => !isExcluded(post, settings.exclude, settings.server));
  posts = [];
  lastSeen = null;
  state = '';
  panels.clear();
  $('feed').replaceChildren($('end'));
  render();
  load();
}

async function load(method = 'loadMore') {
  if (state === 'loading') return;
  const feed = activeFeed;
  state = 'loading';
  drawEnd();
  const result = await feed[method]();
  if (feed !== activeFeed) return; // the filters changed in the meantime
  state = result.status;
  lastError = result.error;
  for (const post of result.posts) {
    posts.push(post);
    panels.set(post.uri, createPanel(post));
    $('end').before(panels.get(post.uri));
  }
  if (result.failed.length) notify(`Couldn't load ${result.failed.map(f => f.label).join(', ')}.`);
  const position = current;
  applyExcludes();
  goTo(position);
}

function applyExcludes() {
  shown = posts.filter(post => !isExcluded(post, settings.exclude, settings.server));
  const allowed = new Set(shown);
  for (const post of posts) panels.get(post.uri).hidden = !allowed.has(post);
  document.body.classList.toggle('blur', settings.blur);
  drawEnd();
}

// Reapplies the excludes, keeping the current post or moving to the next one that's still allowed.
function render() {
  applyExcludes();
  if (!lastSeen) return goTo(0);
  const next = posts.slice(posts.indexOf(lastSeen)).find(post => shown.includes(post));
  goTo(next ? shown.indexOf(next) : shown.length);
}

function goTo(index) {
  current = Math.max(0, Math.min(index, shown.length));
  lastSeen = shown[current] ?? lastSeen;
  const visible = [...shown.slice(current, current + 3).map(post => panels.get(post.uri))];
  for (const panel of visible) panel.querySelectorAll('img').forEach(img => { img.loading = 'eager'; });
  (visible[0] ?? $('end')).scrollIntoView({ block: 'start', behavior: 'instant' });
  if (state === 'more' && shown.length - current < 8) load();
}

function step(direction) {
  const post = shown[current];
  if (!post || !panels.get(post.uri).turn(direction)) goTo(current + direction);
}

function drawEnd() {
  const { server } = settings;
  const errors = {
    login: `${server} needs a login to read this. Choose another server in Filters.`,
    limit: `${server} is limiting requests ${lastError?.resetAt ? `until ${lastError.resetAt.toLocaleTimeString([], { timeStyle: 'short' })}` : 'for now'}.`,
    network: `Couldn't reach ${server}, or it isn't a Mastodon server.`,
  };
  const button = (textContent, method) => el('button', { textContent, onclick: () => load(method) });
  $('end').replaceChildren(...{
    end: [posts.length && !shown.length ? 'No posts left. Remove an exclude to see more.' : 'No more posts.'],
    paused: ['Nothing new in the last few pages because of your excludes.', button('Keep looking', 'loadMore')],
    error: [errors[lastError?.kind] ?? `${server} couldn't answer this request.`, button('Retry', 'retry')],
  }[state] ?? ['Loading…']);
}

function notify(message) {
  $('notice').textContent = message;
  $('notice').hidden = false;
}

// After a swipe, find out which panel it ended on.
let scrollTimer;
$('feed').addEventListener('scroll', () => {
  clearTimeout(scrollTimer);
  scrollTimer = setTimeout(() => {
    const feed = $('feed');
    const index = Math.round(feed.scrollTop / (feed.scrollHeight / (shown.length + 1)));
    if (index !== current) goTo(index);
  }, 100);
});

new ResizeObserver(() => goTo(current)).observe($('feed'));

document.addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.target.closest('input, video')) return;
  const move = {
    ArrowRight: () => step(1), ArrowLeft: () => step(-1),
    ArrowDown: () => goTo(current + 1), ArrowUp: () => goTo(current - 1),
  }[e.key];
  if (!move) return;
  e.preventDefault();
  move();
});
