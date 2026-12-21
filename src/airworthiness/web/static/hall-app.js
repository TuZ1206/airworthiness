/* Same-origin ES modules; no build step or inline scripts required. */
import { main, state, safeURL, renderRail, empty, link, errorBox, sitePath, routePath, staticMode } from './hall-core.js';
import { renderQuality } from './hall-quality.js';
import { renderHome } from './hall-home.js';
import { renderReader, saveReadingPosition, scheduleSave, hashTarget, revealTarget } from './hall-reader.js';

function clearReader() {
  saveReadingPosition();
  state.scrollReady = false;
  state.scrollKey = null;
  state.pane = null;
  state.readingURL = null;
  state.observer?.disconnect();
  state.observer = null;
  for (const dispose of state.disposers) dispose();
  state.disposers = [];
}

async function route({ focus = false } = {}) {
  const pathname = routePath(location.pathname);
  const isQuality = /^\/quality\/?$/.test(pathname || '');
  clearReader();
  state.controller?.abort();
  state.controller = new AbortController();
  const signal = state.controller.signal;
  const generation = ++state.generation;
  const chapterMatch = /^\/chapters\/(ch\d{2})\/?$/i.exec(pathname || '');
  const isHome = pathname === '/';
  const view = chapterMatch ? 'reader' : isQuality ? 'quality' : 'home';
  document.body.dataset.view = view;
  document.title = staticMode ? '适航资源馆 · 在线验收版' : '适航离线资源馆';
  main.setAttribute('aria-busy', 'true');
  if (state.overview) renderRail(state.overview);
  try {
    if (chapterMatch) await renderReader(chapterMatch[1].toLowerCase(), signal, generation);
    else if (isQuality) await renderQuality(signal, generation);
    else if (isHome) await renderHome(signal, generation);
    else main.replaceChildren(empty('页面不存在', '请从资源总览选择章节或资料。', link('返回资源总览', '/', { class: 'button' })));
    if (generation !== state.generation) return;
    if (!chapterMatch) {
      if (location.hash) hashTarget()?.scrollIntoView({ block: 'start' });
      else window.scrollTo(0, 0);
    }
    if (focus) (document.getElementById('reader-title') || hashTarget() || main).focus({ preventScroll: true });
  } catch (error) {
    if (generation === state.generation && !signal.aborted) main.replaceChildren(errorBox(error, () => route()));
  } finally {
    if (generation === state.generation) main.setAttribute('aria-busy', 'false');
  }
}

function samePageTarget(url) {
  if (!state.pane || !state.readingURL || !url.hash) return null;
  const current = new URL(state.readingURL);
  if (current.pathname !== url.pathname || current.search !== url.search) return null;
  const target = hashTarget(url.hash);
  return target && state.pane.contains(target) ? target : null;
}

function navigate(path, { replace = false } = {}) {
  const url = safeURL(sitePath(path));
  if (!url || url.origin !== location.origin || routePath(url.pathname) === null) return;
  const target = samePageTarget(url);
  saveReadingPosition(true);
  if (replace) history.replaceState(history.state, '', url.href);
  else if (url.href !== location.href) history.pushState(null, '', url.href);
  if (target) revealTarget(target);
  else route({ focus: true });
}

document.addEventListener('click', event => {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const anchor = event.target.closest('a');
  if (!anchor || anchor.target === '_blank' || anchor.hasAttribute('download')) return;
  const url = safeURL(anchor.href);
  if (!url || url.origin !== location.origin) return;
  if (!anchor.hasAttribute('data-route') && !samePageTarget(url)) return;
  event.preventDefault();
  navigate(url.pathname + url.search + url.hash);
});

if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
function followHistory() {
  const target = samePageTarget(location);
  if (target) revealTarget(target);
  else route({ focus: true });
}
window.addEventListener('popstate', followHistory);
// Some browsers deliver only hashchange for fragment navigation outside our click handler.
window.addEventListener('hashchange', () => {
  if (state.readingURL && state.readingURL !== location.href) followHistory();
});
window.addEventListener('scroll', scheduleSave, { passive: true });
window.addEventListener('pagehide', saveReadingPosition);
document.addEventListener('visibilitychange', () => { if (document.hidden) saveReadingPosition(); });
state.route = route;
state.navigate = navigate;
route();
