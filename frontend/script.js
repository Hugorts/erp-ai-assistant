'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const input = $('messageInput');
  const provider = $('provider');
  const drawer = $('drawer');
  const navigation = $('navigation');
  const inspector = $('sourcePane');
  const smallNav = matchMedia('(max-width: 820px)');
  const smallInspector = matchMedia('(max-width: 1120px)');
  const titles = {
    customers: 'Клиенты', orders: 'Заказы', sales: 'Продажи',
    stock: 'Остатки', moves: 'Движения', docs: 'Инструкции',
    clarify: 'Уточнение', unsupported: 'Вне области поиска',
  };

  // Each tab owns its sessions. Only a POST or DELETE body can contain an ID.
  const conversations = [];
  function blank() {
    return { id: null, turns: [], draft: '', selected: null, error: '', expired: false };
  }

  let chat = blank();
  let config = null;
  let busy = false;

  function el(tag, className = '', text = '') {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function icon(name) {
    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    const use = document.createElementNS(svgNS, 'use');
    use.setAttribute('href', '#i-' + name);
    svg.setAttribute('aria-hidden', 'true');
    svg.append(use);
    return svg;
  }

  function tile(name) {
    const node = el('span', 'tile ' + name);
    node.append(icon(name));
    return node;
  }

  function action(label, className, handler) {
    const btn = el('button', className);
    btn.type = 'button';
    btn.append(el('span', '', label));
    btn.addEventListener('click', handler);
    return btn;
  }

  function announce(text) {
    $('announce').textContent = text;
  }

  // On compact layouts the same panels move into a native modal dialog.
  function visible(panel) {
    if (drawer.contains(panel)) return drawer.open;
    return !panel.hidden && !(panel === navigation ? smallNav : smallInspector).matches;
  }

  function panelState() {
    $('navBtn').setAttribute('aria-expanded', visible(navigation));
    $('sourceBtn').setAttribute('aria-expanded', visible(inspector));
    $('sourceBtn').hidden = visible(inspector) && !smallInspector.matches;
    chat.turns.forEach(turn => {
      turn.link?.setAttribute('aria-pressed', visible(inspector) && turn === chat.selected);
    });
  }

  function hideDrawer() {
    if (!drawer.open) return;
    drawer.close();
    if (drawer.contains(navigation)) $('workspace').prepend(navigation);
    if (drawer.contains(inspector)) $('workspace').append(inspector);
    panelState();
  }

  function showPanel(panel) {
    const mobile = panel === navigation ? smallNav : smallInspector;
    panel.hidden = false;
    if (mobile.matches) {
      drawer.classList.toggle('right', panel === inspector);
      drawer.setAttribute('aria-label', panel === inspector ? 'Источники' : 'Меню и история');
      drawer.append(panel);
      drawer.showModal();
    }
    panelState();
    if (panel === inspector) $('sources').focus({ preventScroll: true });
  }

  $('navBtn').addEventListener('click', () => {
    if (!visible(navigation)) return showPanel(navigation);
    navigation.hidden = true;
    panelState();
  });
  document.querySelector('.drawer-close').addEventListener('click', hideDrawer);
  $('sourceBtn').addEventListener('click', () => showPanel(inspector));
  $('closeSources').addEventListener('click', () => {
    if (drawer.open) return hideDrawer();
    inspector.hidden = true;
    panelState();
    $('sourceBtn').focus();
  });
  drawer.addEventListener('cancel', event => { event.preventDefault(); hideDrawer(); });
  drawer.addEventListener('click', event => { if (event.target === drawer) hideDrawer(); });
  for (const media of [smallNav, smallInspector]) {
    media.addEventListener('change', () => { hideDrawer(); panelState(); });
  }

  // Presets only fill the composer; no prompt is sent without an explicit submit.
  function preset(text, type, route) {
    const btn = action(type === 'nav-item' ? titles[route] : text, type + ' preset', () => {
      if (busy) return;
      hideDrawer();
      input.value = text;
      input.dispatchEvent(new Event('input'));
      input.focus();
    });
    if (type === 'nav-item') {
      btn.prepend(icon(route));
      btn.title = 'Вставить пример: ' + text;
      btn.dataset.topic = route;
    } else {
      if (type === 'example') btn.prepend(tile(route));
      btn.append(icon('open'));
    }
    return btn;
  }

  function renderPresets() {
    const match = pattern => config.examples.find(text => pattern.test(text));
    const examples = {
      customers: match(/список клиентов/i),
      orders: match(/заказ/i),
      sales: match(/продаж/i),
      stock: match(/остат/i),
      moves: match(/движени/i),
      docs: match(/возврат/i),
    };
    $('topics').replaceChildren();
    $('examples').replaceChildren();
    for (const [route, text] of Object.entries(examples)) {
      if (!text) continue;
      $('topics').append(preset(text, 'nav-item', route));
      if (['orders', 'stock', 'moves', 'docs'].includes(route)) {
        $('examples').append(preset(text, 'example', route));
      }
    }
    $('topicNav').hidden = !$('topics').childElementCount;
    if (!$('examples').childElementCount) {
      config.examples.forEach(text => $('examples').append(preset(text, 'example', 'chat')));
    }
  }

  function addSection(title, glyph, description, quote = false) {
    const section = el('section');
    const heading = el('h3', glyph ? 'source-heading' : 'pane-title', title);
    if (glyph) heading.prepend(tile(glyph));
    section.append(heading);
    if (description) section.append(el(quote ? 'blockquote' : 'p', '', description));
    $('sources').append(section);
    return section;
  }

  function renderSources() {
    const panel = $('sources');
    panel.replaceChildren();
    panel.scrollTop = 0;
    const turn = chat.selected;
    $('sourceCount').hidden = !turn;
    if (!turn) {
      addSection('Данные ERP', 'db', 'Клиенты, заказы, продажи, остатки и движения товаров. Запросы не меняют данные.');
      addSection('База знаний', 'docs', 'Для инструкций здесь появятся название раздела и фрагмент документа.');
      const guide = addSection('Как уточнить ответ', null,
        'Сначала запросите заказы клиента. Затем спросите «А продажи?» в том же диалоге.');
      const orders = config?.examples.find(text => /заказ/i.test(text));
      if (orders) guide.append(preset(orders, 'prompt'));
      const architecture = el('a', 'architecture-link', 'Устройство системы');
      architecture.href = '/static/architecture.html';
      architecture.target = '_blank';
      architecture.rel = 'noopener noreferrer';
      architecture.setAttribute('aria-label', 'Устройство системы (новая вкладка)');
      architecture.append(icon('open'));
      panel.append(architecture);
    } else {
      const { result } = turn;
      $('sourceCount').textContent = result.sources.length;
      panel.append(el('p', 'question-preview', turn.question));
      for (const source of result.sources) {
        addSection(source.title, result.route === 'docs' ? 'docs' : 'db', source.detail, true);
      }
      if (!result.sources.length) addSection('Нет источников', null, 'Для этого ответа источник не указан.');
      const facts = el('dl', 'facts');
      function fact(key, value) {
        const row = el('div');
        row.append(el('dt', '', key), el('dd', '', String(value)));
        facts.append(row);
      }
      fact('Раздел', titles[result.route]);
      if (result.columns.length) fact('Строк в таблице', result.rows.length);
      fact('Обработка', result.generated ? 'Локальная LLM' : 'Без LLM');
      fact('Режим', result.mode === 'demo' ? 'Demo Mode' : 'Connected Mode');
      addSection('Об ответе').append(facts);
      if (turn !== chat.turns.at(-1)) {
        panel.append(action('К последнему ответу', 'prompt', () => selectTurn(chat.turns.at(-1))));
      }
    }
    panelState();
  }

  function selectTurn(turn) {
    chat.selected = turn;
    renderSources();
    showPanel(inspector);
  }

  function resultGrid(result) {
    const grid = el('div', 'grid');
    grid.tabIndex = 0;
    grid.setAttribute('role', 'region');
    grid.setAttribute('aria-label', 'Результаты: ' + titles[result.route]);
    const table = el('table');
    const head = table.createTHead().insertRow();
    const body = table.createTBody();
    const numeric = result.columns.map(name => /сумм|количество|на складе|резерв|свободно|заказов|продажи/i.test(name));
    result.columns.forEach((name, index) => {
      const th = el('th', numeric[index] ? 'numeric' : '', name);
      th.scope = 'col';
      head.append(th);
    });
    result.rows.forEach(values => {
      const row = body.insertRow();
      values.forEach((value, index) => {
        const cell = row.insertCell();
        cell.dataset.column = result.columns[index];
        if (numeric[index]) cell.classList.add('numeric');
        if (value.length > 35) cell.classList.add('long-cell');
        if (result.columns[index] === 'Статус') {
          const state = el('span', 'state', value);
          if (/^выполнен$/i.test(value)) state.classList.add('good');
          if (/^подтвержд[её]н$/i.test(value)) state.classList.add('ready');
          if (/^отмен[её]н$/i.test(value)) state.classList.add('cancelled');
          cell.append(state);
        } else {
          cell.textContent = value;
        }
      });
    });
    grid.append(table);
    return grid;
  }

  const gridWidths = new ResizeObserver(entries => {
    for (const { target } of entries) {
      target.nextElementSibling.hidden = target.scrollWidth <= target.clientWidth;
    }
  });

  function showGrid(result) {
    $('tableTitle').textContent = titles[result.route] + ' · ' + result.rows.length;
    $('fullTable').replaceChildren(resultGrid(result));
    $('tableDialog').showModal();
  }
  $('tableDialog').addEventListener('close', () => $('fullTable').replaceChildren());

  function questionNode(question) {
    const node = el('article', 'turn');
    node.setAttribute('aria-label', 'Запрос и ответ');
    const bubble = el('p', 'user-message', question);
    bubble.prepend(el('span', 'sr-only', 'Вы: '));
    node.append(bubble);
    return node;
  }

  function appendAnswer(node, turn) {
    const { result } = turn;
    const message = el('div', 'assistant-message');
    const byline = el('div', 'byline');
    const mark = el('img');
    mark.src = '/static/mark.svg';
    mark.width = mark.height = 24;
    mark.alt = '';
    byline.append(mark, 'Ассистент', el('time', '', turn.time));
    const hasTable = result.rows.length > 0;
    message.append(byline, el('p', hasTable ? 'answer summary' : 'answer', result.response));
    if (hasTable) {
      const grid = resultGrid(result);
      const note = el('p', 'scroll-note', 'Прокрутите вправо или разверните таблицу.');
      note.hidden = true;
      message.append(grid, note);
      gridWidths.observe(grid);
    }
    if (result.generated) {
      message.append(el('p', 'attribution generated', 'Ответ с участием локальной модели. Сверьте его с источником.'));
    } else if (result.route === 'docs' && result.status === 'ok') {
      message.append(el('p', 'attribution', 'Фрагмент документа · без генерации'));
    }
    const actions = el('div', 'result-actions');
    if (result.sources.length) {
      turn.link = action('Источники · ' + result.sources.length, '', () => selectTurn(turn));
      turn.link.prepend(icon('source'));
      turn.link.setAttribute('aria-controls', 'sourcePane');
      actions.append(turn.link);
    }
    if (hasTable) {
      const expand = action('Развернуть таблицу', '', () => showGrid(result));
      expand.prepend(icon('expand'));
      actions.append(expand);
    }
    if (actions.childElementCount) message.append(actions);
    node.append(message);
  }

  function renderChat() {
    const last = chat.turns.at(-1);
    $('welcomeMessage').hidden = !!last;
    $('currentTitle').textContent = last ? titles[last.result.route] : 'Новый диалог';
    gridWidths.disconnect();
    $('messagesInner').replaceChildren();
    chat.turns.forEach(turn => {
      const node = questionNode(turn.question);
      appendAnswer(node, turn);
      $('messagesInner').append(node);
    });
    if (last && last.result.suggestions.length && !chat.expired) {
      const follow = el('div', 'next');
      last.result.suggestions.forEach(text => follow.append(preset(text, 'follow-up')));
      $('messagesInner').lastElementChild.append(follow);
    }
    document.querySelectorAll('[data-topic]').forEach(btn => {
      btn.toggleAttribute('data-active', btn.dataset.topic === last?.result.route);
    });
    renderSources();
    renderHistory();
    const area = $('messagesArea');
    const latest = $('messagesInner').lastElementChild;
    if (!latest) area.scrollTop = 0;
    else if (latest.firstElementChild.offsetHeight > area.clientHeight / 2) {
      latest.querySelector('.assistant-message').scrollIntoView({ block: 'start' });
    } else latest.scrollIntoView({ block: 'start' });
  }

  function renderHistory() {
    $('historyCount').textContent = conversations.length || '';
    $('history').replaceChildren();
    for (const entry of conversations) {
      const title = entry.turns[0]?.question ?? 'Черновик: ' + entry.draft;
      const btn = action(title, 'nav-item lock', () => switchTo(entry));
      btn.prepend(icon('chat'));
      btn.title = title;
      if (entry === chat) btn.setAttribute('aria-current', 'page');
      $('history').append(btn);
    }
  }

  function remember() {
    const old = conversations.indexOf(chat);
    if (old >= 0) conversations.splice(old, 1);
    if (chat.turns.length || chat.draft.trim()) conversations.unshift(chat);
  }

  function switchTo(next) {
    if (busy) return;
    hideDrawer();
    remember();
    chat.turns.forEach(turn => { delete turn.link; });
    announce('');
    chat = next;
    input.value = chat.draft;
    renderChat();
    controls();
    input.focus({ preventScroll: true });
  }

  function controls() {
    const locked = !config || busy || chat.expired;
    input.disabled = busy || chat.expired;
    input.rows = Math.max(2, Math.min(5, input.value.split('\n').length));
    $('counter').hidden = input.value.length < 800;
    $('counter').classList.toggle('limit', input.value.length >= input.maxLength);
    $('counter').textContent = input.value.length + '/' + input.maxLength;
    $('sendButton').disabled = locked || !input.value.trim() || input.value.length > input.maxLength;
    provider.disabled = locked;
    $('clearChatBtn').hidden = !chat.turns.length && !input.value;
    $('errorBox').hidden = !chat.error;
    $('errorBox').textContent = chat.error;
    if (chat.expired) {
      $('errorBox').append(action('Новый диалог', 'lock', () => switchTo({ ...blank(), draft: chat.draft })));
    }
    for (const item of document.querySelectorAll('.preset')) item.disabled = locked;
    for (const item of document.querySelectorAll('.lock, #newChatBtn, #clearChatBtn, #retryBtn, #refreshBtn')) {
      item.disabled = busy;
    }
  }

  function showProvider() {
    const local = provider.value === 'local';
    provider.hidden = provider.options.length < 2;
    $('providerLabel').hidden = !provider.hidden;
    $('providerLabel').textContent = !config ? 'Нет подключения' : local ? 'Локальная модель' : 'Ответы по шаблону';
    $('privacy').hidden = !local;
    $('privacy').textContent = local
      ? 'Для инструкций локальная модель получает вопрос и фрагменты документа, но не строки таблиц ERP.'
      : '';
    $('hint').hidden = local;
  }

  function service(id, up) {
    const label = $(id);
    label.className = up === true ? 'up' : up === false ? 'down' : 'unknown';
    label.textContent = up === true ? (id === 'database' ? 'Доступны' : 'Доступна') : up === false ? 'Нет связи' : 'Неизвестно';
  }

  function strings(items) {
    return Array.isArray(items) && items.every(item => typeof item === 'string');
  }

  // Never render exception text, URLs, markup or arbitrary error bodies.
  async function request(url, method = 'GET', body) {
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), method === 'POST' ? 45000 : 10000);
    try {
      const options = {
        method, signal: abort.signal, mode: 'same-origin', credentials: 'omit',
        redirect: 'error', cache: 'no-store',
      };
      if (body) {
        options.headers = { 'Content-Type': 'application/json' };
        options.body = JSON.stringify(body);
        // Keep a verifiable Origin for same-origin JSON requests in Gecko.
        // Do not share the document path or inherit its no-referrer policy here.
        options.referrer = window.location.origin + '/';
        options.referrerPolicy = 'same-origin';
      }
      const response = await fetch(url, options);
      if (method === 'DELETE') {
        if (response.status === 204) return;
        throw new Error('HTTP', { cause: response.status });
      }
      if (!response.ok && !(url === '/health' && response.status === 503)) {
        throw new Error('HTTP', { cause: response.status });
      }
      return await response.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function refresh() {
    if (busy) return;
    busy = true;
    controls();
    const [health, options] = await Promise.allSettled([request('/health'), request('/api/providers')]);
    const status = health.value;
    const available = options.value;
    const lastChoice = provider.value;
    service('database', status?.database);
    service('knowledge', status?.knowledge);
    provider.replaceChildren();
    config = null;
    if (['demo', 'connected'].includes(available?.mode) && Array.isArray(available.providers)
        && strings(available.examples) && (!status?.mode || status.mode === available.mode)) {
      for (const item of available.providers) {
        if (item?.id === 'mock' || (item?.id === 'local' && available.mode === 'connected')) {
          provider.add(new Option(item.id === 'mock' ? 'Без модели' : item.name, item.id));
        }
      }
      if (provider.length) {
        config = available;
        const choices = Array.from(provider.options, option => option.value);
        provider.value = choices.includes(lastChoice) ? lastChoice
          : choices.includes(config.default) ? config.default : choices[0];
        renderPresets();
      }
    }
    const demo = config?.mode === 'demo';
    $('modeName').textContent = !config ? 'Нет подключения' : demo ? 'Demo Mode' : 'Connected Mode';
    $('modeDetail').textContent = !config ? 'Проверьте сервисы'
      : demo ? 'Синтетические данные · без LLM' : 'Данные и документы';
    showProvider();
    const trouble = !config ? 'Не удалось получить настройки. Проверьте подключение.'
      : !status ? 'Не удалось проверить состояние сервисов.'
      : !status.database && !status.knowledge ? 'Нет связи с данными ERP и базой знаний.'
      : !status.database ? 'Данные ERP недоступны. Можно искать инструкции.'
      : !status.knowledge ? 'База знаний недоступна. Можно искать данные ERP.' : '';
    $('noticeText').textContent = trouble;
    $('notice').hidden = !trouble;
    $('topicNav').hidden = !config;
    $('examples').hidden = !config;
    renderSources();
    busy = false;
    controls();
    announce(trouble || 'Сервисы доступны.');
  }

  function validResult(result) {
    return result?.mode === config.mode && ['mock', 'local'].includes(result.provider)
      && typeof result.generated === 'boolean'
      && (!result.generated || (result.mode === 'connected' && result.provider === 'local' && result.route === 'docs'))
      && typeof result.response === 'string' && !!result.response.trim()
      && typeof (result.session_id ?? chat.id) === 'string' && !!(result.session_id ?? chat.id)
      && Object.hasOwn(titles, result.route) && ['ok', 'empty', 'clarify', 'unsupported'].includes(result.status)
      && strings(result.columns) && Array.isArray(result.rows)
      && result.rows.every(row => strings(row) && row.length === result.columns.length)
      && Array.isArray(result.sources) && result.sources.every(src =>
        typeof src?.title === 'string' && typeof src?.detail === 'string')
      && strings(result.suggestions);
  }

  function failure(error) {
    if (error.name === 'AbortError') return 'Сервис не ответил вовремя. Повторите запрос.';
    if (error.cause === 403) return 'Локальный сервер отклонил запрос. Скопируйте вопрос и обновите страницу по адресу из Терминала.';
    if (error.cause === 429) return 'Слишком много запросов. Подождите немного и повторите.';
    if ([400, 413, 422].includes(error.cause)) return 'Проверьте текст вопроса и его длину.';
    if (error.cause === 503) return 'Источник временно недоступен. Повторите запрос позже.';
    if (error instanceof TypeError) return 'Нет связи с сервером. Проверьте подключение и повторите запрос.';
    return 'Не удалось получить ответ. Вопрос сохранён в поле ввода.';
  }

  async function sendMessage(event) {
    event.preventDefault();
    const question = input.value.trim();
    if (busy || !config || !question || chat.expired || input.value.length > input.maxLength) return;
    const body = { message: question, provider: provider.value };
    if (chat.id) body.session_id = chat.id;
    busy = true;
    chat.error = '';
    input.value = '';
    controls();
    $('welcomeMessage').hidden = true;
    $('messagesInner').append(questionNode(question));
    $('pending').hidden = false;
    $('messagesArea').scrollTop = $('messagesArea').scrollHeight;
    try {
      const data = await request('/api/chat', 'POST', body);
      if (!validResult(data)) throw new Error('Unexpected response');
      const { session_id: id, ...result } = data;
      chat.id = id ?? chat.id;
      const time = new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
      chat.selected = { question, result, time };
      chat.turns.push(chat.selected);
      chat.draft = '';
      remember();
      announce(result.response);
    } catch (error) {
      chat.draft = input.value = question;
      chat.expired = !!chat.id && error.cause === 404;
      chat.error = chat.expired
        ? 'Срок диалога истёк. Начните новый и повторите вопрос с контекстом.'
        : failure(error);
    } finally {
      busy = false;
      $('pending').hidden = true;
      renderChat();
      controls();
      if (!drawer.open && !smallNav.matches) input.focus({ preventScroll: true });
    }
  }

  async function clearChat() {
    if (busy) return;
    busy = true;
    controls();
    let cleared = true;
    if (chat.id && !chat.expired) {
      try {
        await request('/api/chat', 'DELETE', { session_id: chat.id });
      } catch (error) {
        cleared = error.cause === 404;
      }
    }
    busy = false;
    if (!cleared) {
      chat.error = 'Не удалось очистить диалог на сервере. Повторите попытку.';
      controls();
      return;
    }
    chat.turns = [];
    chat.draft = '';
    switchTo(blank());
    announce('Диалог очищен.');
  }

  $('chatForm').addEventListener('submit', sendMessage);
  input.addEventListener('input', () => {
    chat.draft = input.value;
    chat.error = '';
    controls();
  });
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!busy && !event.repeat) $('chatForm').requestSubmit();
    }
  });
  provider.addEventListener('change', showProvider);
  $('newChatBtn').addEventListener('click', () => switchTo(blank()));
  $('clearChatBtn').addEventListener('click', () => $('clearDialog').showModal());
  $('clearDialog').addEventListener('close', () => {
    if ($('clearDialog').returnValue === 'clear') clearChat();
    $('clearDialog').returnValue = '';
  });
  $('refreshBtn').addEventListener('click', refresh);
  $('retryBtn').addEventListener('click', refresh);
  panelState();
  refresh();
})();
