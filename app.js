// Mastodon media viewer. Plain script, no dependencies: open index.html to run it.

// ---------- Filters ----------
// A filter is {type: 'tag' | 'account' | 'text', value}, or several hashtags and at most one account
// that must all match: {type: 'all', value: '@ana@example.com #moss'}.

// Servers store #zürich as "zurich", so hashtags are compared without accents.
function tagKey(name) {
  return name.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').normalize('NFC')
    .replace(/ß/g, 'ss').replace(/æ/g, 'ae').replace(/ø/g, 'o').replace(/ł/g, 'l').replace(/ı/g, 'i').replace(/[đð]/g, 'd');
}

// Returns null if the input can't be understood.
function parseFilter(input, server) {
  const value = input.trim().toLowerCase().replace(/\s+/g, ' ');
  if (/^[#@].* /.test(value)) {
    const parts = value.split(' ').map(word => parseFilter(word, server));
    if (parts.some(f => !f || f.type === 'text')) return null;
    const unique = parts.filter((f, i) => parts.findIndex(g => sameFilter(f, g)) === i);
    if (unique.filter(f => f.type === 'account').length > 1) return null; // a post has one author
    return unique.length === 1 ? unique[0] : { type: 'all', value: unique.map(filterLabel).join(' ') };
  }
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
  return { tag: '#' + value, account: '@' + value, text: `"${value}"`, all: value }[type];
}

// The single filters that must all match.
function partsOf(filter) {
  return filter.type === 'all' ? filter.value.split(' ').map(word => parseFilter(word)) : [filter];
}

function sameFilter(a, b) {
  const key = filter => partsOf(filter).map(f => (f.type === 'tag' ? '#' + tagKey(f.value) : filterLabel(f))).sort().join(' ');
  return key(a) === key(b);
}

// For filters read from storage, which may be damaged.
function isFilter(filter, types) {
  return types.includes(filter?.type) && typeof filter.value === 'string' && filter.value !== ''
    && (filter.type !== 'all' || parseFilter(filter.value)?.type === 'all');
}

// Servers leave the domain out for their own accounts.
function fullAcct(account, server) {
  return (account.acct.includes('@') ? account.acct : `${account.acct}@${server}`).toLowerCase();
}

// The post's HTML as a detached document that is only read from, with line breaks as text.
function parsePost(html) {
  const { body } = new DOMParser().parseFromString(html, 'text/html');
  body.querySelectorAll('script, style').forEach(e => e.remove());
  body.querySelectorAll('br').forEach(e => e.replaceWith('\n'));
  body.querySelectorAll('li').forEach(e => e.append('\n'));
  body.querySelectorAll('p, ul, ol, pre, blockquote').forEach(e => e.append('\n\n'));
  return body;
}

function plainText(html) {
  return parsePost(html).textContent.replace(/\n{3,}/g, '\n\n').trim();
}

// The text to show, as strings and {text, href} links, without the block of hashtags at the end.
function postText(html) {
  const parts = [''];
  const addText = text => { if (typeof parts.at(-1) === 'string') parts.push(parts.pop() + text); else parts.push(text); };
  const walk = node => {
    for (const child of node.childNodes) {
      const href = child.tagName === 'A' ? child.getAttribute('href') : null;
      if (child.nodeType === Node.TEXT_NODE) addText(child.data);
      else if (/^https?:\/\//i.test(href) && !child.textContent.startsWith('#')) parts.push({ text: child.textContent, href });
      else walk(child);
    }
  };
  walk(parsePost(html));
  const tidy = parts.map(part => (typeof part === 'string' ? part.replace(/\n{3,}/g, '\n\n') : part));
  if (typeof tidy.at(-1) === 'string') tidy.push(stripTrailingTags(tidy.pop()).trimEnd());
  if (typeof tidy[0] === 'string') tidy[0] = tidy[0].trimStart();
  return tidy;
}

function stripTrailingTags(text) {
  return text.replace(/(?:(?:^|\s+)#[\p{L}\p{M}\p{N}_·]+)+\s*$/u, '');
}

function containsWords(text, words) {
  const escaped = words.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(`(?<![\\p{L}\\p{N}_])${escaped}(?![\\p{L}\\p{N}_])`, 'iu').test(text.replace(/\s+/g, ' '));
}

function matchesAny(post, filters, server) {
  const text = [plainText(post.content), post.spoiler_text, ...post.media_attachments.map(m => m.description || '')].join('\n');
  const matches = f =>
    f.type === 'tag' ? post.tags.some(t => tagKey(t.name) === tagKey(f.value))
      : f.type === 'account' ? fullAcct(post.account, server) === f.value
        : containsWords(text, f.value);
  return filters.some(filter => partsOf(filter).every(matches));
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

// Ids are numbers on Mastodon and letters on some compatible servers. Both sort this way.
function isNewer(a, b) {
  return a.length === b.length ? a > b : a.length > b.length;
}

function inRange(id, [newest, oldest]) {
  return !isNewer(id, newest) && !isNewer(oldest, id);
}

// Merges all sources into one list, newest first. Each source is paged separately, and a post is
// only taken once every source has been loaded at least that far back.
// Optional: startId, to load only older posts; seen, the posts to skip.
function createFeed(server, show, isAllowed, { startId = '', seen = [] } = {}) {
  const source = (filters, getPath) =>
    ({ filters, label: filters.map(filterLabel).join(', '), ranges: seenRanges(seen, filters[0]), getPath, buffer: [], maxId: startId, done: false, error: null });
  const tags = show.filter(f => f.type === 'tag');
  const sources = show.filter(f => f.type !== 'tag').map(f => {
    const account = partsOf(f).find(part => part.type === 'account');
    const [first, ...others] = partsOf(f).filter(part => part.type === 'tag').map(part => encodeURIComponent(part.value));
    if (!account) return source([f], async () => `timelines/tag/${first}?${others.slice(0, TAGS_PER_REQUEST - 1).map(t => `all[]=${t}&`).join('')}`);
    let id;
    return source([f], async () => {
      id ??= (await api(server, 'accounts/lookup?acct=' + encodeURIComponent(account.value))).id;
      return `accounts/${id}/statuses?${first ? `tagged=${first}&` : ''}`;
    });
  });
  // Hashtags can only share a request if the same posts can be skipped for all of them.
  const alike = Object.values(Object.groupBy(tags, f => JSON.stringify(seenRanges(seen, f))));
  const groups = alike.flatMap(list => list.flatMap((_, i) => (i % TAGS_PER_REQUEST ? [] : [list.slice(i, i + TAGS_PER_REQUEST)])));
  for (const group of groups) {
    const [first, ...others] = group.map(f => encodeURIComponent(f.value));
    sources.push(source(group, async () => `timelines/tag/${first}?${others.map(t => `any[]=${t}&`).join('')}`));
  }
  const loaded = new Set();
  let newestId = ''; // of everything the server returned, including posts that are skipped
  const isSeen = post => seen.some(s => s.ranges.some(r => inRange(post.id, r)) && matchesAny(post, [s], server));

  async function fetchPage(s) {
    const range = s.maxId && s.ranges.find(r => inRange(s.maxId, r));
    if (range) s.maxId = range[1]; // jump to the end of the stretch that was already seen
    try {
      const page = await api(server, await s.getPath() + 'only_media=true&limit=40' + (s.maxId && '&max_id=' + s.maxId));
      if (!Array.isArray(page)) throw new ApiError('network');
      // The server can't check every combination of hashtags, so check again here.
      s.buffer = page.filter(post => (s.filters[0].type !== 'all' || matchesAny(post, s.filters, server)) && !isSeen(post));
      s.done = !page.length;
      if (!page.length) return;
      s.maxId = page.at(-1).id;
      if (!newestId || isNewer(page[0].id, newestId)) newestId = page[0].id;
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
      failed.push(...broken.map(s => ({ label: s.label, filters: s.filters, error: s.error })));
      if (sources.length && sources.every(s => s.error)) return result('error', sources[0].error);

      const live = sources.filter(s => !s.done && !s.error);
      if (!live.length) return result('end');
      while (live.every(s => s.buffer.length)) {
        const newest = live.reduce((a, b) => (isNewer(b.buffer[0].id, a.buffer[0].id) ? b : a));
        const post = newest.buffer.shift();
        post.media_attachments = post.media_attachments.filter(m => ['image', 'gifv', 'video'].includes(m.type));
        if (loaded.has(post.uri) || !post.media_attachments.length) continue;
        loaded.add(post.uri);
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
  return { loadMore, retry, newestId: () => newestId };
}

// ---------- Viewer ----------

const $ = id => document.getElementById(id);

let settings; // {tabs: [{id, show: filter[], exclude: filter[]}], active: id, photos, videos, blur, skipSeen, server}; only change() may replace it

function tab() {
  return settings.tabs.find(t => t.id === settings.active);
}

// What's loaded and on screen in the current tab.
let activeFeed;
let pending = null; // the answer activeFeed is waiting for
let posts = []; // everything loaded, including excluded posts
let shown = []; // the posts that aren't excluded
let current = 0; // index in shown; shown.length means the end panel
let lastSeen = null; // the post to return to when excludes change
let held = null; // the post that stays on screen although it was just excluded, until the user moves on
let state = ''; // 'loading', or the status of the last load
let lastError = null;
let panels = new Map(); // post uri -> panel
const views = new Map(); // tab id -> all of this, for the tabs opened before

// Text always goes in as plain text, never as HTML.
function el(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}

function chip(filter, nameLabel, onName, removeLabel, onRemove) {
  const label = filterLabel(filter);
  const name = el('button', { className: 'name', textContent: label, title: `${nameLabel} ${label}`, onclick: onName });
  const title = `${removeLabel} ${label}`;
  return el('span', { className: 'chip' }, name, el('button', { className: 'remove', textContent: '×', title, ariaLabel: title, onclick: onRemove }));
}

function postChip(filter) {
  const node = chip(filter, 'Show', () => showFilter(filter), 'Exclude', () => {
    if (node.classList.contains('excluded')) return removeFilter('exclude', filter);
    held = shown[current]; // so more can be excluded from the same post
    excludeFilter(filter);
  });
  node.mark = () => {
    const excluded = tab().exclude.some(f => sameFilter(f, filter));
    const button = node.querySelector('.remove');
    node.classList.toggle('excluded', excluded);
    button.title = button.ariaLabel = `${excluded ? 'Stop excluding' : 'Exclude'} ${filterLabel(filter)}`;
  };
  return node;
}

function mediaElement(m) {
  const src = m.url || m.remote_url || m.preview_url;
  const alt = m.description || '';
  if (m.type === 'image') return el('img', { loading: 'lazy', src, alt, title: alt, draggable: false });
  const video = el('video', { preload: 'none', src, poster: m.preview_url || '', controls: true, muted: true, playsInline: true, loop: m.type === 'gifv', title: alt });
  video.onvolumechange = () => {
    const silent = video.muted || !video.volume;
    if (video !== activeVideo || (silent && video === refusedSound)) return; // our doing, not the user's
    refusedSound = null;
    wantSound = !silent;
  };
  return video;
}

function createPanel(post) {
  const media = post.media_attachments.map(mediaElement);
  const count = el('span', { className: 'count' });
  const warning = el('div', { className: 'warning' }, el('strong', { textContent: post.spoiler_text || 'Sensitive media' }), 'Tap to reveal');
  const stage = el('div', { className: 'stage' }, el('div', { className: 'media' }, ...media), count, warning);

  const tags = new Map(post.tags.map(t => [tagKey(t.name), { type: 'tag', value: t.name.toLowerCase() }]));
  const link = (textContent, href) => (/^https?:\/\//i.test(href) ? [el('a', { className: 'open', target: '_blank', rel: 'noopener', textContent, href })] : []);
  const info = el('div', { className: 'info' },
    el('div', { className: 'chips' }, postChip({ type: 'account', value: fullAcct(post.account, settings.server) }),
      ...link('Open profile', post.account.url)),
    el('p', { className: 'spoiler', textContent: post.spoiler_text, hidden: !post.spoiler_text }),
    el('p', { className: 'text' }, ...postText(post.content).map(part => (typeof part === 'string' ? part
      : el('a', { href: part.href, target: '_blank', rel: 'noopener', textContent: part.text })))),
    el('div', { className: 'chips' }, ...[...tags.values()].map(postChip)),
    el('p', { className: 'meta' }, new Date(post.created_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }),
      ...link('Open original', post.url || post.uri).flatMap(a => [' · ', a])));

  const node = el('article', { className: 'post' }, stage, info);
  node.classList.toggle('sensitive', post.sensitive);
  let item = media[0];
  const wanted = () => media.filter(m => (m.tagName === 'VIDEO' ? settings.videos : settings.photos));
  // Shows the current item, or the first one if the current kind is turned off.
  node.refresh = () => {
    const items = wanted();
    if (!items.includes(item)) item = items[0];
    media.forEach(m => { m.hidden = m !== item; });
    count.hidden = items.length < 2;
    count.textContent = `${items.indexOf(item) + 1} of ${items.length}`;
  };
  node.refresh();
  // Reveals the post or turns to another photo. Returns false if there's nothing left to do here.
  node.turn = direction => {
    const items = wanted();
    const next = items[items.indexOf(item) + direction];
    if (node.matches('body.blur .sensitive:not(.revealed)')) node.classList.add('revealed');
    else if (next) item = next;
    else return false;
    node.refresh();
    return true;
  };
  stage.onclick = e => {
    if (e.target.tagName === 'VIDEO') return;
    const box = stage.getBoundingClientRect();
    step(e.clientX < box.left + box.width * 0.3 ? -1 : 1);
  };
  return node;
}

// Loads the feed from the newest post. With keep, it keeps that post and the ones before it,
// as far as they're still in Show, and loads only what comes after.
function start(keep = null) {
  const { server } = settings, { show } = tab();
  activeFeed = createFeed(server, show, isAllowed, { startId: keep?.id, seen: settings.skipSeen ? seenOn(seenBefore, seenKey()) : [] });
  pending = null;
  startRun(keep);
  posts = keep ? posts.slice(0, posts.indexOf(keep) + 1).filter(post => matchesAny(post, show, server)) : [];
  const kept = new Map(posts.map(post => [post.uri, panels.get(post.uri)]));
  panels.forEach((panel, uri) => { if (!kept.has(uri)) { panel.remove(); panels.delete(uri); } });
  const stays = posts.includes(keep);
  if (!stays) held = null;
  lastSeen = stays ? keep : posts.at(-1) ?? null;
  state = 'more'; // so that goTo loads the first posts
  applyFilters();
  goTo(stays ? shown.indexOf(keep) : shown.length);
}

// Puts the current tab's posts away, to be shown again by openView().
function closeView(id) {
  views.set(id, { activeFeed, pending, posts, lastSeen, state, lastError, panels, run, atEnd: current === shown.length });
  panels.forEach(panel => panel.remove());
  panels = new Map();
  held = null;
}

// Shows the current tab where it was left, or loads it if it wasn't open yet.
function openView() {
  const view = views.get(settings.active);
  if (!view) return start();
  ({ activeFeed, pending, posts, lastSeen, state, lastError, panels, run } = view);
  if (state === 'loading') state = 'more'; // load() then picks up the pending answer
  recorded = '';
  $('end').before(...panels.values());
  if (!view.atEnd) return render();
  applyFilters();
  goTo(shown.length);
}

function isAllowed(post) {
  const { photos, videos, server } = settings, { exclude } = tab();
  return post.media_attachments.some(m => (m.type === 'image' ? photos : videos)) && !matchesAny(post, exclude, server);
}

async function load(method = 'loadMore') {
  if (state === 'loading') return;
  state = 'loading';
  drawEnd();
  const atEnd = current === shown.length;
  const feed = activeFeed;
  const answer = pending ??= feed[method]();
  try {
    const result = await answer;
    if (answer !== pending) return; // the filters or the tab changed in the meantime
    pending = null;
    for (const post of result.posts) {
      panels.set(post.uri, createPanel(post));
      posts.push(post);
      $('end').before(panels.get(post.uri));
    }
    state = result.status;
    lastError = result.error;
    if (state !== 'error') result.failed.forEach(f => f.filters.forEach(filter => run.delete(filterLabel(filter))));
    if (result.failed.length) {
      const { error } = result.failed[0];
      const reason = error.kind === 'notfound' ? '' : explain(error) + ' ';
      notify(`${reason}Couldn't load ${result.failed.map(f => f.label).join(', ')}.`, { keep: true });
    }
  } catch (error) { // an answer we didn't expect: say so instead of loading forever
    if (feed !== activeFeed) return;
    pending = null;
    console.error(error);
    state = 'error';
    lastError = new ApiError('http');
  }
  const position = current;
  applyFilters();
  // Only scroll if new posts took the place of the end panel. Otherwise it could interrupt a swipe.
  if (atEnd) goTo(position); else settle(position);
}

function applyFilters() {
  shown = posts.filter(post => post === held || isAllowed(post));
  const allowed = new Set(shown);
  for (const post of posts) {
    panels.get(post.uri).hidden = !allowed.has(post);
    panels.get(post.uri).refresh();
  }
  document.body.classList.toggle('blur', settings.blur);
  drawEnd();
}

// Reapplies the filters to what's loaded, keeping the current post or moving to the next one that's still allowed.
function render() {
  applyFilters();
  if (!lastSeen) return goTo(0);
  const next = posts.slice(posts.indexOf(lastSeen)).find(post => shown.includes(post));
  goTo(next ? shown.indexOf(next) : shown.length);
}

function goTo(index) {
  settle(index);
  (panels.get(shown[current]?.uri) ?? $('end')).scrollIntoView({ block: 'start', behavior: 'instant' });
}

// Makes this the current post without scrolling to it.
function settle(index) {
  current = Math.max(0, Math.min(index, shown.length));
  if (held && shown[current] !== held) {
    const target = shown[current];
    held = null;
    applyFilters();
    current = target ? shown.indexOf(target) : shown.length;
  }
  lastSeen = shown[current] ?? lastSeen;
  const visible = [...shown.slice(current, current + 3).map(post => panels.get(post.uri))];
  for (const panel of visible) {
    panel.querySelectorAll('img').forEach(img => { img.loading = 'eager'; });
    panel.querySelectorAll('.chip').forEach(node => node.mark());
  }
  recordSeen();
  updateVideo();
  if (state === 'more' && shown.length - current < 8 && (settings.photos || settings.videos)) load();
}

function step(direction) {
  const post = shown[current];
  if (post && panels.get(post.uri).turn(direction)) updateVideo();
  else goTo(current + direction);
}

// Plays the video on screen, and pauses and mutes the one that just left it. A video that stays
// on screen is left alone, so the user's own pause and sound settings hold.
let activeVideo = null;
let wantSound = true; // the user's last choice on any video counts for all that follow
let refusedSound = null; // the video the browser only allowed without sound
function updateVideo() {
  const panel = document.hidden || !shown[current] ? null : panels.get(shown[current].uri);
  const blurred = panel?.matches('body.blur .sensitive:not(.revealed)');
  const video = (!blurred && panel?.querySelector('video:not([hidden])')) || null;
  if (video === activeVideo) return;
  if (activeVideo) {
    activeVideo.pause();
    activeVideo.muted = true;
    activeVideo.blur(); // or keys would still reach it
  }
  activeVideo = video;
  if (!video) return;
  video.muted = !wantSound;
  video.play().catch(error => {
    // Browsers refuse sound until the user has tapped or pressed a key, so play without it.
    if (error.name !== 'NotAllowedError' || video !== activeVideo) return;
    refusedSound = video;
    video.muted = true;
    video.play().catch(() => {}); // refused altogether, for example to save battery; the controls still work
  });
}
document.addEventListener('visibilitychange', updateVideo);

function explain(error) {
  const { server } = settings;
  return {
    login: `${server} needs a login to read this. Choose another server in Filters.`,
    limit: `${server} is limiting requests ${error.resetAt ? `until ${error.resetAt.toLocaleTimeString([], { timeStyle: 'short' })}` : 'for now'}.`,
    network: `Couldn't reach ${server}, or it isn't a Mastodon server.`,
  }[error.kind] ?? `${server} couldn't answer this request.`;
}

function drawEnd() {
  const button = (textContent, method) => el('button', { textContent, onclick: () => load(method) });
  if (!tab().show.length) return $('end').replaceChildren('Add a hashtag or account above to start.');
  if (!settings.photos && !settings.videos) return $('end').replaceChildren('Photos and videos are both turned off in Filters.');
  const nothing = settings.skipSeen ? 'No new posts.' : 'No more posts.';
  $('end').replaceChildren(...{
    end: [shown.length ? 'No more posts.' : posts.length ? 'No posts left. Change your filters to see more.' : nothing],
    paused: ['Nothing new in the last few pages because of your filters.', button('Keep looking', 'loadMore')],
    error: [lastError && explain(lastError), button('Retry', 'retry')],
  }[state] ?? ['Loading…']);
}

// Goes away by itself, unless it's something the user shouldn't miss.
let noticeTimer;
function notify(message, { undo, keep } = {}) {
  clearTimeout(noticeTimer);
  const hide = () => { $('notice').hidden = true; };
  $('notice').replaceChildren(el('span', { textContent: message, title: message }),
    ...(undo ? [el('button', { textContent: 'Undo', onclick: () => { hide(); undo(); } })] : []),
    ...(keep ? [el('button', { textContent: 'OK', onclick: hide })] : []));
  $('notice').hidden = false;
  if (!keep) noticeTimer = setTimeout(hide, 3000);
}

// After a swipe, find out which panel it ended on.
let scrollTimer;
$('feed').addEventListener('scroll', () => {
  clearTimeout(scrollTimer);
  scrollTimer = setTimeout(() => {
    const feed = $('feed');
    const index = Math.round(feed.scrollTop / (feed.scrollHeight / (shown.length + 1)));
    if (index === current) return;
    if (held) goTo(index); else settle(index); // leaving a held post removes it, which moves the others
  }, 100);
});

new ResizeObserver(() => goTo(current)).observe($('feed'));

document.addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || document.fullscreenElement) return;
  if (e.target.closest('input:not([type=checkbox])')) return;
  const move = {
    ArrowRight: () => step(1), ArrowLeft: () => step(-1),
    ArrowDown: () => goTo(current + 1), ArrowUp: () => goTo(current - 1),
  }[e.key];
  if (!move) return;
  e.preventDefault();
  e.stopPropagation(); // a video that was clicked would also change its volume or position
  move();
}, true);

// ---------- Seen posts ----------
// Saved per server and tab, for each hashtag and account, as ranges of post ids: everything from the
// newest to the oldest id of a range has been on screen, or was hidden by the filters.
// {'mastodon.social': [{type, value, ranges: [[newest, oldest], ...]}]}
// Tabs don't share them, because a post that one tab excludes may be wanted in another.

const SEEN_KEY = 'mastodon-media-viewer-seen';

function loadSeen() {
  try {
    return { ...JSON.parse(localStorage.getItem(SEEN_KEY)) };
  } catch {
    return {}; // blocked or damaged
  }
}

function saveSeen(seen) {
  try {
    localStorage.setItem(SEEN_KEY, JSON.stringify(seen));
  } catch { /* blocked: nothing is skipped next time */ }
}

// The first tab has no id, so it uses what was saved before there were tabs.
function seenKey() {
  return settings.server + (settings.active && ' ' + settings.active);
}

function seenOn(seen, key) {
  const isRange = r => Array.isArray(r) && r.length === 2 && r.every(id => typeof id === 'string');
  return Array.isArray(seen[key])
    ? seen[key].filter(s => isFilter(s, ['tag', 'account', 'all']) && Array.isArray(s.ranges)).map(s => ({ ...s, ranges: s.ranges.filter(isRange) }))
    : [];
}

function seenRanges(seen, filter) {
  return seen.find(s => sameFilter(s, filter))?.ranges ?? [];
}

// Adds a range and joins it with the ones it overlaps. Newest first.
function addRange(ranges, [newest, oldest]) {
  const apart = ranges.filter(r => isNewer(oldest, r[0]) || isNewer(r[1], newest));
  for (const r of ranges) {
    if (apart.includes(r)) continue;
    if (isNewer(r[0], newest)) newest = r[0];
    if (isNewer(oldest, r[1])) oldest = r[1];
  }
  return [...apart, [newest, oldest]].sort((a, b) => (isNewer(a[0], b[0]) ? -1 : 1));
}

// Normally only posts from earlier visits are skipped, so adding a filter doesn't hide what was just on screen.
let seenBefore = loadSeen();

// Where the uninterrupted stretch that's being looked at began, for each source: label -> post id.
// Sources that failed are left out, because posts may be missing.
let run = new Map();
let recorded = '';

function startRun(keep) {
  const start = filter => (keep ? run.get(filterLabel(filter)) ?? keep.id : null); // null: the feed's newest post
  run = new Map(tab().show.map(filter => [filterLabel(filter), start(filter)]));
  recorded = '';
}

function recordSeen() {
  const oldest = (shown[current] ?? posts.at(-1))?.id;
  if (!oldest || oldest === recorded) return;
  recorded = oldest;
  const key = seenKey();
  const all = loadSeen();
  let list = seenOn(all, key);
  for (const filter of tab().show) {
    const label = filterLabel(filter);
    if (!run.has(label)) continue;
    if (!run.get(label)) run.set(label, activeFeed.newestId());
    if (isNewer(oldest, run.get(label))) continue; // scrolled up to before this source was added
    const ranges = addRange(seenRanges(list, filter), [run.get(label), oldest]);
    list = [...list.filter(s => !sameFilter(s, filter)), { ...filter, ranges }];
  }
  saveSeen({ ...all, [key]: list });
}

$('reset').onclick = () => {
  const restore = (stored, before) => { saveSeen(stored); seenBefore = before; views.clear(); start(); };
  const previous = [loadSeen(), seenBefore];
  restore({}, {});
  notify('Seen posts were reset', { undo: () => restore(...previous) });
};

// ---------- Settings and filter panel ----------

const STORAGE_KEY = 'mastodon-media-viewer';
const OPTIONS = ['photos', 'videos', 'blur', 'skipSeen']; // checkboxes, all on by default

function loadSettings() {
  let stored;
  try {
    stored = JSON.parse(localStorage.getItem(STORAGE_KEY));
  } catch { /* blocked or damaged: use the defaults */ }
  const filters = (list, types) => (Array.isArray(list) ? list : []).filter(f => isFilter(f, types));
  const tabs = (Array.isArray(stored?.tabs) && stored.tabs.length ? stored.tabs : [stored]).map(t => ({ // before there were tabs, the filters weren't in one
    id: typeof t?.id === 'string' ? t.id : '',
    show: filters(t?.show, ['tag', 'account', 'all']),
    exclude: filters(t?.exclude, ['tag', 'account', 'text', 'all']),
  }));
  return {
    tabs,
    active: (tabs.find(t => t.id === stored?.active) ?? tabs[0]).id,
    photos: stored?.photos !== false,
    videos: stored?.videos !== false,
    blur: stored?.blur !== false,
    skipSeen: stored?.skipSeen !== false,
    server: (typeof stored?.server === 'string' && cleanServer(stored.server)) || 'mastodon.social',
  };
}

function saveSettings() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch { /* blocked: settings last until the page is closed */ }
}

function cleanServer(input) {
  const server = input.trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/.*$/, '');
  return /^(localhost|[\p{L}\p{N}-]+(\.[\p{L}\p{N}-]+)+)(:\d+)?$/u.test(server) ? server : null;
}

function change(next, message) {
  const previous = settings, { show } = tab();
  const moved = next.active !== previous.active;
  if (moved) closeView(previous.active);
  settings = next;
  saveSettings();
  if (editing && !tab()[editing.list].includes(editing.filter)) stopEditing();
  drawPanel();
  if (message) notify(message, { undo: () => change(previous) });
  else $('notice').hidden = true; // an older Undo would revert this change as well
  const differs = (...keys) => keys.some(key => JSON.stringify(previous[key]) !== JSON.stringify(next[key]));
  if (moved) return openView();
  const showDiffers = JSON.stringify(show) !== JSON.stringify(tab().show);
  // Also skip this visit's posts.
  if (differs('skipSeen')) seenBefore = loadSeen();
  else if (showDiffers && !shown[current]) seenBefore = { ...seenBefore, [seenKey()]: loadSeen()[seenKey()] };
  if (differs('server', 'skipSeen')) {
    views.clear();
    start();
  } else if (showDiffers) start(posts.indexOf(shown[current]) > 0 ? shown[current] : null); // at the first post or the end, begin with the newest
  else render();
}

// The settings with other filters in the current tab.
function withTab(lists) {
  return { ...settings, tabs: settings.tabs.map(t => (t === tab() ? { ...t, ...lists } : t)) };
}

function addTab() {
  const id = String(Date.now());
  change({ ...settings, tabs: [...settings.tabs, { id, show: [], exclude: [] }], active: id });
  $('add').elements.filter.focus();
}

function closeTab() {
  const { tabs } = settings;
  const i = tabs.indexOf(tab());
  change({ ...settings, tabs: tabs.toSpliced(i, 1), active: (tabs[i + 1] ?? tabs[i - 1]).id }, `Closed ${tabName(tab())}`);
}

function tabName({ show }) {
  return show.map(filterLabel).join(', ').replace(/(@[^@\s]+)@[^\s,]+/g, '$1') || 'New tab'; // accounts without their server
}

// The filter from the panel that's being changed in the text box, as {list, filter}.
let editing = null;

function startEditing(list, filter) {
  editing = { list, filter };
  drawPanel();
  const input = $('add').elements.filter;
  input.value = filter.type === 'text' ? filter.value : filterLabel(filter);
  input.focus();
}

function stopEditing() {
  editing = null;
  $('add').elements.filter.value = '';
  drawPanel();
}

// The list with the filter added, or in the place of the one being edited.
function withFilter(list, filter, replaced) {
  return replaced ? tab()[list].map(f => (f === replaced ? filter : f)) : [...tab()[list], filter];
}

// These return whether the filter was added.
async function showFilter(filter, replaced) {
  const label = filterLabel(filter);
  if (filter.type === 'text') return notify("Text can only be excluded. Mastodon can't search text without a login."), false;
  if (tab().show.some(f => f !== replaced && sameFilter(f, filter))) return notify(`${label} is already in the list.`), false;
  const account = partsOf(filter).find(f => f.type === 'account');
  if (account) {
    const { active } = settings;
    try {
      await api(settings.server, 'accounts/lookup?acct=' + encodeURIComponent(account.value));
    } catch (e) {
      return notify(e.kind === 'notfound' ? `${settings.server} doesn't know ${filterLabel(account)}.` : explain(e)), false;
    }
    if (settings.active !== active) return notify(`${label} wasn't added, because you changed tabs.`), false;
  }
  const exclude = tab().exclude.filter(f => !sameFilter(f, filter)); // or adding it would do nothing visible
  change(withTab({ show: withFilter('show', filter, replaced), exclude }), `Showing ${label}`);
  return true;
}

function excludeFilter(filter, replaced) {
  const label = filterLabel(filter);
  if (tab().exclude.some(f => f !== replaced && sameFilter(f, filter))) return notify(`${label} is already in the list.`), false;
  change(withTab({ exclude: withFilter('exclude', filter, replaced) }), `Excluded ${label}`);
  return true;
}

function removeFilter(list, filter) {
  change(withTab({ [list]: tab()[list].filter(f => !sameFilter(f, filter)) }), `Removed ${filterLabel(filter)}`);
}

function drawPanel() {
  const { show, exclude } = tab();
  drawTabs();
  $('counts').textContent = `: ${show.length} shown, ${exclude.length} excluded`;
  if (!show.length) $('filters').open = true;
  for (const list of ['show', 'exclude']) {
    $(list).replaceChildren(...tab()[list].map(f => {
      const node = chip(f, 'Edit', () => startEditing(list, f), 'Remove', () => removeFilter(list, f));
      node.querySelector('.name').ariaLabel = `Edit ${filterLabel(f)}`;
      node.classList.toggle('editing', f === editing?.filter);
      return node;
    }));
  }
  for (const button of $('add').querySelectorAll('button')) button.hidden = Boolean(button.value) === Boolean(editing);
  for (const option of OPTIONS) $(option).checked = settings[option];
  $('server').value = settings.server;
}

function drawTabs() {
  $('tabs').replaceChildren(...settings.tabs.map(t => {
    const active = t === tab();
    const title = t.show.map(filterLabel).join(', ') || 'New tab';
    const name = el('button', { className: 'name', textContent: tabName(t), title, ariaCurrent: active, onclick: () => { if (!active) change({ ...settings, active: t.id }); } });
    const close = `Close ${tabName(t)}`;
    return el('span', { className: active ? 'tab active' : 'tab' }, name,
      ...(active && settings.tabs.length > 1 ? [el('button', { className: 'remove', textContent: '×', title: close, ariaLabel: close, onclick: closeTab })] : []));
  }), el('button', { className: 'new', textContent: '+', title: 'Add a tab', ariaLabel: 'Add a tab', onclick: addTab }));
  $('tabs').querySelector('.active').scrollIntoView({ block: 'nearest', inline: 'center' });
}

$('add').onsubmit = async e => {
  e.preventDefault();
  const input = e.target.elements.filter;
  const filter = parseFilter(input.value, settings.server);
  if (!filter) return notify('Use #hashtag, @user@server, a word, or #several #together.');
  if (editing && sameFilter(filter, editing.filter)) return stopEditing();
  const typed = input.value;
  const list = editing?.list ?? e.submitter?.value;
  const added = await (list === 'exclude' ? excludeFilter : showFilter)(filter, editing?.filter);
  if (added && input.value === typed) input.value = '';
};

for (const option of OPTIONS) {
  $(option).onchange = e => change({ ...settings, [option]: e.target.checked });
}

$('cancel').onclick = stopEditing;
$('add').onkeydown = e => { if (e.key === 'Escape' && editing) stopEditing(); };

$('server').onchange = e => {
  const server = cleanServer(e.target.value);
  if (!server) return notify("That doesn't look like a server name.");
  if (server === settings.server) return drawPanel();
  change({ ...settings, server }, `Now reading from ${server}`);
};

settings = loadSettings();
drawPanel();
start();
