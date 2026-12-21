/* Local question navigation. Only user-submitted text goes to the same-origin service. */
import { el, list, sourceStatus, link, chapterURL, officialLink, staticMode, api } from './hall-core.js';
import { isOriginalPath } from './hall-document-view.js';

const examples = [
  ['材料设计值', '材料强度性能和设计值应该查哪一条？'],
  ['工艺变更', '制造工艺变更应查哪些文件？'],
  ['疲劳与损伤容限', '疲劳与损伤容限要求在哪里规定？']
];
const modeLabels = { local: '本机检索', fallback: '已回到本机检索', deepseek: 'DeepSeek 改写 · 本机检索', mock: '模拟改写 · 本机检索' };
const text = value => typeof value === 'string' ? value.trim() : '';
// Keep one result in memory for Back from the reader. Never store consent or resubmit a question.
let previous = null;

function candidateLinks(item) {
  const match = /^CH(0[1-9])-S\d{3}$/.exec(item?.source_id);
  if (!match || item.chapter_id !== 'ch' + match[1]) return null;
  const source = chapterURL(item.chapter_id, item.source_id, '');
  const locator = text(item.locator);
  const allowed = item.document_status === 'effective' && !item.evidence_restricted &&
    !['metadata', 'excerpt'].includes(item.content_kind) &&
    !['rejected', 'revoked', 'update_required'].includes(item.review_status);
  const precise = allowed && /^(?:clause|chapter|page|paragraph|section)-[0-9a-z-]+$/.test(locator);
  const pdf = text(item.pdf_url);
  const [path, fragment] = pdf.split('#');
  const validPDF = isOriginalPath(item.source_id, path) &&
    (!pdf.includes('#') || (pdf.indexOf('#') === pdf.lastIndexOf('#') && /^page=[1-9]\d*$/.test(fragment)));
  return { href: source + (precise ? '#reading-' + locator : ''), precise, pdf: validPDF ? pdf : '' };
}

function candidateCard(item, paths, index) {
  const label = paths.precise ? text(item.locator_label) || '正文位置' : '来源页';
  const heading = link(item.title || item.source_id, paths.href);
  const quote = paths.precise && text(item.quote);
  return el('li', { class: 'question-card' },
    el('div', { class: 'question-rank' },
      el('span', { 'aria-label': `推荐顺序 ${index + 1}` }, `0${index + 1}`),
      link(`第 ${Number(item.chapter_id.slice(2))} 章 · ${item.chapter_title || '章节导读'}`,
        chapterURL(item.chapter_id, '', '')), el('small', {}, item.source_id)),
    el('h3', {}, heading), sourceStatus(item, { reader: true }),
    el('p', { class: 'question-reason' }, text(item.reason) || '可从这份资料的目录开始核对。'),
    quote ? el('blockquote', {}, quote) : null,
    !paths.precise ? el('p', { class: 'question-limitation' },
      '仅提供查找线索，未定位到可核对的原文段落。') : null,
    el('div', { class: 'question-actions' },
      link(`查看${label} →`, paths.href, { class: 'question-locate' }),
      paths.pdf ? el('a', { href: paths.pdf, target: '_blank', rel: 'noopener noreferrer' }, 'PDF 原件 ↗') : null,
      officialLink(item.official_url, '官方来源 ↗')));
}

function renderMatches(container, data, clear) {
  const cards = [];
  const seen = new Set();
  for (const item of list(data.items)) {
    const paths = candidateLinks(item);
    if (!paths || seen.has(item.source_id)) continue;
    seen.add(item.source_id);
    cards.push(candidateCard(item, paths, cards.length));
    if (cards.length === 3) break;
  }
  const terms = [...new Set(list(data.terms).map(text).filter(Boolean))].slice(0, 8);
  const title = cards.length ? `建议查阅的资料 · ${cards.length}` : '未找到可推荐的资料';
  const mode = Object.hasOwn(modeLabels, data.mode) ? modeLabels[data.mode] : modeLabels.local;
  const heading = el('h2', { tabindex: '-1' }, title);
  container.replaceChildren(
    el('div', { class: 'question-summary' }, heading, el('span', {}, mode),
      el('button', { class: 'text-button', type: 'button', onclick: clear }, '清除结果')),
    ...(text(data.message) ? [el('p', { class: 'question-message' }, data.message)] : []),
    ...(terms.length ? [el('p', { class: 'question-terms' }, '检索词', terms.map(term => el('span', {}, term)))] : []),
    cards.length ? el('ol', { class: 'question-cards' }, cards) :
      el('p', {}, '可尝试输入具体的材料名称、文号或条款号，也可以使用下方的全文检索。'),
    el('p', { class: 'question-caution' },
      '推荐结果只供查找资料。引用前请对照官方原件，核实文件版本、适用范围和专业审核状态。'));
  container.hidden = false;
  return heading;
}

function questionNavigation(prefill, signal) {
  if (staticMode) return null;
  const restored = previous?.url === location.href ? previous : null;
  const initial = restored?.question || (prefill || '').replace(/[\r\n]+/g, ' ').slice(0, 200);
  const input = el('input', { type: 'text', id: 'navigation-question', required: true, maxlength: 200,
    autocomplete: 'off', value: initial, placeholder: '例如，复合材料的设计值应查哪一条？',
    'aria-describedby': 'question-help' });
  const submit = el('button', { type: 'submit', class: 'button button-primary' }, '查找资料 →');
  const consent = el('input', { type: 'checkbox', disabled: true, autocomplete: 'off' });
  const consentLabel = el('span', {}, '仅在本机检索');
  const privacy = el('label', { class: 'question-consent' }, consent, consentLabel);
  const status = el('span', { class: 'question-feedback', role: 'status', 'aria-live': 'polite' });
  const results = el('section', { id: 'navigation-results', class: 'question-results',
    'aria-label': '问题检索结果', hidden: true });
  const badge = el('span', { class: 'question-mode' }, '本机检索');
  let available = false;
  let pending = null;

  function setConsent(value) {
    consent.checked = Boolean(value && available && !pending);
    badge.textContent = consent.checked ? '本次允许外发' : '本机检索';
    submit.textContent = consent.checked ? '确认外发并查找 →' : '查找资料 →';
  }
  function clearResults() {
    previous = null;
    results.hidden = true;
    results.replaceChildren();
    status.textContent = '';
    input.setCustomValidity('');
    setConsent(false);
  }
  function reset() {
    clearResults();
    input.value = '';
    input.focus();
  }
  const samples = examples.map(([label, prompt]) => el('button', {
    type: 'button', title: prompt, 'aria-label': `示例：${prompt}`, onclick: () => {
      clearResults();
      input.value = prompt;
      input.focus();
    }
  }, label));
  const cancel = el('button', { type: 'button', class: 'text-button', hidden: true,
    onclick: () => pending?.abort() }, '取消检索');
  const form = el('form', { class: 'question-form', 'aria-labelledby': 'question-title', autocomplete: 'off' },
    el('div', { class: 'question-heading' },
      el('h2', { id: 'question-title' }, el('label', { for: input.id }, '按问题找资料')), badge),
    el('p', { id: 'question-help' }, '用一句话描述问题，最多推荐 3 份资料，供你回到原文核对。'),
    el('div', { class: 'question-input' }, input, submit),
    el('div', { class: 'question-examples' }, '试试', samples),
    privacy, el('div', { class: 'question-progress' }, status, cancel));
  const panel = el('section', { id: 'question-navigation', class: 'question-panel', tabindex: '-1',
    'aria-labelledby': 'question-title' }, form);

  function busy(active) {
    input.readOnly = active;
    submit.disabled = active;
    cancel.hidden = !active;
    consent.disabled = active || !available;
    for (const sample of samples) sample.disabled = active;
    results.setAttribute('aria-busy', String(active));
  }

  consent.addEventListener('change', () => setConsent(consent.checked));
  input.addEventListener('input', clearResults);
  signal.addEventListener('abort', () => pending?.abort(), { once: true });
  api('/api/navigation', signal).then(config => {
    if (signal.aborted) return;
    available = config.model_available === true;
    consent.disabled = Boolean(pending) || !available;
    consentLabel.textContent = available
      ? '我同意仅本次将问题发送给 DeepSeek 改写检索词。请勿输入敏感信息。'
      : 'DeepSeek 改写未启用，问题仅在本机处理。';
  }).catch(() => { consentLabel.textContent = '暂时无法检查改写服务，仅使用本机检索。'; });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (pending || signal.aborted) return;
    const question = input.value.trim();
    if (!question) {
      input.setCustomValidity('请先输入问题。');
      input.reportValidity();
      return;
    }
    const allowExternal = available && consent.checked;
    clearResults();
    const controller = new AbortController();
    pending = controller;
    const timer = setTimeout(() => controller.abort('timeout'), 45000);
    busy(true);
    if (allowExternal) badge.textContent = '正在请求改写';
    status.textContent = allowExternal ? '正在请求 DeepSeek 改写，再从本机查找资料…' : '正在检索本机资料…';
    try {
      const response = await fetch('/api/navigation', {
        method: 'POST', mode: 'same-origin', redirect: 'error', signal: controller.signal,
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ question, allow_external: allowExternal })
      });
      const data = await response.json();
      if (signal.aborted || controller.signal.aborted) return;
      if (!response.ok || !Array.isArray(data?.items)) {
        status.textContent = response.status === 400 && text(data?.error) ? data.error : '本机检索暂不可用，请重试或使用下方全文检索。';
        return;
      }
      status.textContent = '';
      const heading = renderMatches(results, data, reset);
      previous = { question, data, url: location.href };
      heading.focus({ preventScroll: true });
      results.scrollIntoView({ block: 'nearest' });
    } catch {
      if (signal.aborted) return;
      status.textContent = controller.signal.reason === 'timeout' ? '检索超时，请重试。' :
        controller.signal.aborted ? '已停止等待结果。' : '无法连接本机检索服务，请重试或使用下方全文检索。';
    } finally {
      clearTimeout(timer);
      pending = null;
      busy(false);
      setConsent(false);
    }
  });
  if (restored) renderMatches(results, restored.data, reset);
  const tools = el('nav', { class: 'local-tools', 'aria-label': '本机工具' },
    el('a', { href: '/review-workbench' }, '审核工作台 ↗'),
    el('a', { href: '/mentor-demo' }, '演示指引 ↗'));
  return { panel, results, tools };
}

export { questionNavigation };
