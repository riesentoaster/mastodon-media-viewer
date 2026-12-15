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
