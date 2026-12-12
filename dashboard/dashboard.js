'use strict';

const stages = new Map([
  ['idea', 'Idea'], ['planning', 'Planning'], ['owner', 'Needs owner'],
  ['building', 'Building'], ['ci', 'CI'], ['merging', 'Merging'], ['shipped', 'Shipped'],
]);
const checks = ['ci-core', 'ci-ios'];
const statuses = new Map([
  ['passing', 'passing'], ['failing', 'failing'], ['pending', 'pending'],
  ['skipped', 'skipped'], ['cancelled', 'cancelled'], ['unknown', 'unknown'],
  ['not-applicable', 'n/a'],
]);
const minute = 60_000;
const week = 7 * 24 * 60 * minute;
const relative = new Intl.RelativeTimeFormat(undefined, { numeric: 'always', style: 'narrow' });
const $ = (id) => document.getElementById(id);
let snapshot;
let cardSignature;

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function utc(value) {
  return typeof value === 'string'
    && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)$/.test(value)
    && Number.isFinite(Date.parse(value));
}

function valid(data) {
  return data && utc(data.updatedAt) && Array.isArray(data.cards) && data.cards.every((c) =>
    c && stages.has(c.stage) && ['issue', 'pr'].includes(c.kind)
    && Number.isSafeInteger(c.number) && c.number > 0 && typeof c.title === 'string'
    && c.title.trim() && utc(c.updatedAt) && c.checks
    && checks.every((check) => statuses.has(c.checks[check])));
}

function card(item) {
  const row = node('li', 'card');
  const type = item.kind === 'pr' ? 'PR' : 'Issue';
  const id = `${type} #${item.number}`;
  const title = node('a', '', item.title);
  title.href = `https://github.com/kivarsha/changelog/${item.kind === 'pr' ? 'pull' : 'issues'}/${item.number}`;
  title.id = `${item.kind}-${item.number}`;
  title.setAttribute('aria-label', `${item.title}, ${id}`);
  const identifier = node('p', 'identifier');
  const time = node('time');
  time.dateTime = item.updatedAt;
  time.title = `Last updated ${new Date(item.updatedAt).toUTCString()}`;
  identifier.append(node('span', '', id), time);
  row.append(identifier, title);
  if (item.kind === 'pr') {
    const list = node('ul', 'checks');
    list.setAttribute('aria-label', 'Required checks');
    for (const key of checks) {
      const state = item.checks[key];
      list.append(node('li', `check ${state}`, `${key}: ${statuses.get(state)}`));
    }
    row.append(list);
  }
  return row;
}

function updateAges() {
  for (const time of $('lanes').querySelectorAll('time')) {
    const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(time.dateTime)) / minute));
    const age = minutes < 1 ? 'Just now' : minutes < 60 ? relative.format(-minutes, 'minute')
      : minutes < 1440 ? relative.format(-Math.floor(minutes / 60), 'hour')
      : relative.format(-Math.floor(minutes / 1440), 'day');
    setText(time, age);
    time.setAttribute('aria-label', `Last updated: ${age}`);
    time.classList.toggle('aged', minutes >= week / minute && !time.closest('.shipped'));
  }
}

function draw(data) {
  const groups = new Map([...stages.keys()].map((key) => [key, []]));
  for (const item of data.cards) groups.get(item.stage).push(item);
  $('owners').textContent = groups.get('owner').length;
  $('open-prs').textContent = data.cards.filter((c) => c.kind === 'pr' && c.stage !== 'shipped').length;
  $('shipped').textContent = groups.get('shipped').length;
  const dispatches = data.humanDispatches72h;
  $('dispatches').textContent = Number.isSafeInteger(dispatches) && dispatches >= 0 ? dispatches : 'Unknown';
  $('total').hidden = false;
  $('total').textContent = `${data.cards.length} ${data.cards.length === 1 ? 'item' : 'items'}`;

  const signature = JSON.stringify(data.cards);
  if (signature === cardSignature) return;
  const focused = $('lanes').contains(document.activeElement) ? document.activeElement.id : '';
  const fragment = document.createDocumentFragment();
  for (const [key, label] of stages) {
    const items = groups.get(key);
    const lane = node('section', `lane ${key}`);
    const header = node('div', 'lane-header');
    const heading = node('h3', '', label);
    heading.id = `lane-${key}`;
    lane.setAttribute('aria-labelledby', heading.id);
    header.append(heading, node('span', 'count', items.length));
    lane.append(header);
    if (items.length) {
      const list = node('ul', 'cards');
      for (const item of items) list.append(card(item));
      lane.append(list);
    } else {
      lane.append(node('p', 'vacant', 'No items'));
    }
    fragment.append(lane);
  }
  $('lanes').replaceChildren(fragment);
  if (focused) ($(focused) || $('board')).focus({ preventScroll: true });
  cardSignature = signature;
}

function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function updateState(failed) {
  const age = snapshot ? Date.now() - Date.parse(snapshot.updatedAt) : 0;
  const stale = snapshot && age > 60 * minute;
  const state = failed ? 'offline' : stale ? 'stale' : 'current';
  $('state').className = `state ${state}`;
  setText($('state'), failed ? 'Refresh failed' : stale ? 'Stale' : 'Up to date');
  if (snapshot) {
    const stamp = new Date(snapshot.updatedAt);
    const text = `Updated ${stamp.toLocaleString(undefined, {
      year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
      timeZone: 'UTC',
    })} UTC`;
    setText($('updated'), text);
  }
  let message = '';
  if (failed) message = snapshot
    ? 'Could not refresh the board. Showing the last snapshot. Retrying in a minute.'
    : 'Could not load the board. Retrying in a minute.';
  else if (stale) message = 'The last snapshot is over an hour old. Open an item on GitHub for its current status.';
  if (snapshot && !snapshot.cards.length) message += `${message ? ' ' : ''}No issues or pull requests in this snapshot.`;
  $('notice').className = message ? 'notice' : '';
  setText($('notice'), message);
  if (!snapshot) {
    for (const id of ['owners', 'open-prs', 'shipped']) $(id).textContent = 'N/A';
    $('dispatches').textContent = 'Unknown';
  }
}

let refreshing = false;
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20_000);
  try {
    const response = await fetch('./data.json', {
      mode: 'same-origin', credentials: 'omit', redirect: 'error', cache: 'no-store', signal: controller.signal,
    });
    if (!response.ok) throw new Error('Snapshot unavailable');
    const data = await response.json();
    if (!valid(data)) throw new Error('Invalid snapshot');
    draw(data);
    snapshot = data;
    updateState(false);
  } catch {
    updateState(true);
  } finally {
    clearTimeout(timeout);
    updateAges();
    refreshing = false;
  }
}
refresh();
setInterval(refresh, minute);
