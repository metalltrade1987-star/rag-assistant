/* ============================================================
   RAG Assistant — логика интерфейса (vanilla JS, без зависимостей)
   ============================================================ */

const $ = (id) => document.getElementById(id);

const els = {
  messages: $("messages"), welcome: $("welcome"),
  input: $("input"), sendBtn: $("sendBtn"), composer: $("composer"),
  pillModel: $("pillModel"), pillChunks: $("pillChunks"), pillConn: $("pillConn"),
  dropzone: $("dropzone"), fileInput: $("fileInput"), docList: $("docList"),
  sidebar: $("sidebar"), overlay: $("overlay"), menuBtn: $("menuBtn"),
  openSettings: $("openSettings"), settingsModal: $("settingsModal"),
  setBaseUrl: $("setBaseUrl"), setModel: $("setModel"), setApiKey: $("setApiKey"),
  setTemp: $("setTemp"), setTopK: $("setTopK"), testStatus: $("testStatus"),
  setProvider: $("setProvider"), curConn: $("curConn"), providerHelp: $("providerHelp"),
  hintBase: $("hintBase"), hintModel: $("hintModel"), hintKey: $("hintKey"),
  testConn: $("testConn"), saveSettings: $("saveSettings"), cancelSettings: $("cancelSettings"),
  toasts: $("toasts"),
};

let busy = false;

/* ---------------- Утилиты ---------------- */

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/** Минимальный markdown: **жирный**, *курсив*, `код`, блоки кода, списки, абзацы. */
function renderMarkdown(text) {
  let h = escapeHtml(text);
  h = h.replace(/```([\w]*)\n([\s\S]*?)```/g, (_, lang, code) => `<pre><code>${code}</code></pre>`);
  h = h.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  h = h.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
  h = h.replace(/(^|\s)\*([^*\n]+)\*/g, "$1<i>$2</i>");
  h = h.replace(/^\s*[-•]\s+(.*)$/gm, "<p>• $1</p>");
  h = h.replace(/\n{2,}/g, "</p><p>").replace(/\n/g, "<br>");
  return `<p>${h}</p>`;
}

function toast(text, type = "") {
  const t = document.createElement("div");
  t.className = `toast ${type}`;
  t.textContent = text;
  els.toasts.appendChild(t);
  setTimeout(() => t.remove(), 5000);
}

function scrollBottom() {
  els.messages.scrollTop = els.messages.scrollHeight;
}

/* ---------------- Статус ---------------- */

async function refreshStatus() {
  try {
    const r = await fetch("/api/status");
    const s = await r.json();

    els.pillModel.textContent = `⚙️ ${s.llm_model}`;
    els.pillModel.title = `${s.llm_base_url}`;
    els.pillChunks.textContent = `🗂 ${s.indexed_chunks >= 0 ? s.indexed_chunks : "?"} чанков`;

    const conn = $("pillConn");
    // Если чанки есть и запрос к модели не падал — считаем связь рабочей.
    // Точную проверку делает кнопка «Проверить соединение».
    const dot = conn.querySelector(".dot");
    dot.className = "dot " + (s.indexed_chunks >= 0 ? "ok" : "warn");
    conn.lastChild.textContent = s.indexed_chunks >= 0 ? " подключено" : " не проверено";

    renderDocs(s.documents || []);
    const cl = $("connLine");
    if (cl) cl.textContent = `Сейчас: ${s.llm_model} @ ${s.llm_base_url}`;
    const ws = $("welcomeStatus");
    if (ws) {
      ws.innerHTML = `Сейчас: <b>${escapeHtml(s.llm_model)}</b> @ ${escapeHtml(s.llm_base_url)} · ` +
        `проиндексировано: ${s.indexed_chunks >= 0 ? s.indexed_chunks : "?"} чанков · ` +
        `документов: ${(s.documents || []).length}`;
    }
    return s;
  } catch {
    const dot = $("pillConn").querySelector(".dot");
    dot.className = "dot err";
    $("pillConn").lastChild.textContent = " сервер недоступен";
    return null;
  }
}

function renderDocs(docs) {
  els.docList.innerHTML = "";
  if (!docs.length) {
    els.docList.innerHTML = `<li class="muted">Пока пусто — загрузи документы выше</li>`;
    return;
  }
  for (const d of docs) {
    const li = document.createElement("li");
    li.innerHTML = `<span title="${escapeHtml(d.source)}">📄 ${escapeHtml(d.source)}</span>
                    <span class="chunks">${d.chunks} чн.</span>`;
    els.docList.appendChild(li);
  }
}

/* ---------------- Сообщения чата ---------------- */

function addMessage(role, html) {
  if (els.welcome) els.welcome.remove();
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.innerHTML = `<div class="avatar">${role === "user" ? "🧑" : "🤖"}</div>
                   <div class="bubble">${html}</div>`;
  els.messages.appendChild(div);
  scrollBottom();
  return div.querySelector(".bubble");
}

function renderSources(sources) {
  if (!sources || !sources.length) return "";
  const cards = sources.map((s, i) => `
    <div class="source-card">
      <div class="source-head">
        <b>[${i + 1}] ${escapeHtml(s.source)}</b>
        <span class="badge">chunk ${s.chunk ?? "?"}</span>
        <span class="score-bar" title="релевантность ${s.score}"><i style="width:${Math.round(Math.max(0, Math.min(1, s.score)) * 100)}%"></i></span>
      </div>
      <div class="source-preview">${escapeHtml(s.preview || "")}…</div>
    </div>`).join("");
  return `<details class="sources"><summary>Источники: ${sources.length}</summary>${cards}</details>`;
}

/* ---------------- Отправка вопроса (стриминг) ---------------- */

async function ask(question) {
  const userBubble = addMessage("user", renderMarkdown(question));
  const botBubble = addMessage("assistant", `<span class="cursor"></span>`);
  botBubble.classList.add("cursor-host");

  let sourcesHtml = "";
  let answer = "";

  const res = await fetch("/ask/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!res.ok || !res.body) {
    let detail = `HTTP ${res.status}`;
    try { detail = (await res.json()).detail || detail; } catch { /* пусто */ }
    throw new Error(detail);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line) continue;

      let ev;
      try { ev = JSON.parse(line); } catch { continue; }

      if (ev.type === "sources") {
        sourcesHtml = renderSources(ev.sources);
      } else if (ev.type === "token") {
        answer += ev.text;
        botBubble.innerHTML = renderMarkdown(answer) + sourcesHtml;
        scrollBottom();
      } else if (ev.type === "error") {
        throw new Error(ev.text);
      } else if (ev.type === "done") {
        botBubble.innerHTML = renderMarkdown(answer) + sourcesHtml;
      }
    }
  }
  botBubble.classList.remove("cursor-host");
  botBubble.innerHTML = renderMarkdown(answer || "…") + sourcesHtml;
}

async function onSubmit(e) {
  e.preventDefault();
  const q = els.input.value.trim();
  if (!q || busy) return;

  busy = true;
  els.sendBtn.disabled = true;
  els.input.value = "";
  autoGrow();

  try {
    await ask(q);
  } catch (err) {
    addMessage("assistant",
      `⚠️ <b>Не получилось ответить.</b><br><span class="muted">${escapeHtml(err.message)}</span>` +
      `<p class="muted">Проверь подключение (⚙️ Настроить подключение → «Проверить соединение»).</p>`);
  } finally {
    busy = false;
    els.sendBtn.disabled = false;
    els.input.focus();
  }
}

/* ---------------- Загрузка документов ---------------- */

async function uploadFiles(fileList) {
  const files = [...fileList];
  if (!files.length) return;

  toast(`Загружаю ${files.length} файл(ов)…`);
  const fd = new FormData();
  for (const f of files) fd.append("files", f);

  try {
    const r = await fetch("/upload", { method: "POST", body: fd });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);

    toast(`✅ Готово: +${data.chunks_added} чанков из ${data.saved.length} файл(ов)`, "ok");
    if (data.errors && data.errors.length) {
      toast(`⚠️ Пропущено: ${data.errors.join("; ")}`, "err");
    }
    refreshStatus();
  } catch (err) {
    toast(`❌ Ошибка загрузки: ${err.message}`, "err");
  }
}

function initUpload() {
  els.dropzone.addEventListener("click", () => els.fileInput.click());
  els.fileInput.addEventListener("change", () => {
    uploadFiles(els.fileInput.files);
    els.fileInput.value = "";
  });

  for (const ev of ["dragover", "dragenter"]) {
    els.dropzone.addEventListener(ev, (e) => { e.preventDefault(); els.dropzone.classList.add("dragover"); });
  }
  for (const ev of ["dragleave", "drop"]) {
    els.dropzone.addEventListener(ev, (e) => { e.preventDefault(); els.dropzone.classList.remove("dragover"); });
  }
  els.dropzone.addEventListener("drop", (e) => uploadFiles(e.dataTransfer.files));
}

/* ---------------- Настройки ---------------- */

/* Тихая проверка связи с моделью при загрузке страницы:
   пилюля в топбаре + строка статуса на приветственном экране. */
async function pingConn() {
  try {
    const r = await fetch("/api/settings/test", { method: "POST" });
    const d = await r.json();
    const conn = els.pillConn;
    const dot = conn.querySelector(".dot");
    if (d.ok) {
      dot.className = "dot ok";
      conn.lastChild.textContent = " подключено";
    } else {
      dot.className = "dot err";
      conn.lastChild.textContent = " нет связи";
    }
    const ws = $("welcomeStatus");
    if (ws) {
      ws.innerHTML += d.ok
        ? ` · связь с моделью: <b style="color:var(--ok)">✅ есть</b>`
        : ` · связь с моделью: <b style="color:var(--err)">❌ нет</b>`;
    }
    return !!d.ok;
  } catch { /* сервер недоступен — об этом уже сказал refreshStatus */ return false; }
}

const PRESETS = {
  ollama:    { base: "http://localhost:11434/v1", model: "llama3.1:8b" },
  lmstudio:  { base: "http://localhost:1234/v1", model: "" },
  gigachat:  { base: "https://api.giga.chat/v1", model: "GigaChat-2" },
  yandexgpt: { base: "https://llm.api.cloud.yandex.net/v1/openai", model: "yandexgpt/latest" },
  openai:    { base: "https://api.openai.com/v1", model: "gpt-4o-mini" },
};

function presetFor(baseUrl) {
  const b = (baseUrl || "").trim().replace(/\/+$/, "");
  for (const [name, p] of Object.entries(PRESETS)) {
    if (p.base.replace(/\/+$/, "") === b) return name;
  }
  return "";
}

const PROVIDER_INFO = {
  gigachat: {
    help: `<b>GigaChat</b> — облачная модель Сбера; бесплатного тарифа хватит, чтобы начать.<ol>` +
      `<li>Зарегистрируйся на <a href="https://developers.sber.ru/ru/llms" target="_blank" rel="noopener">developers.sber.ru</a>.</li>` +
      `<li>Создай ключ в настройках сервиса — получишь длинную строку (часто заканчивается на <code>==</code>).</li>` +
      `<li>Вставь её в поле <b>«API-ключ»</b> ниже и нажми «Проверить соединение».</li></ol>` +
      `<span class="muted">OAuth-токен приложение получает само — больше ничего не нужно.</span>`,
    hints: {
      base: "Оставь как есть — это адрес API GigaChat.",
      model: "GigaChat-2-Pro — бесплатный тариф тянет его уверенно; базовая GigaChat-2 иногда не видит ответ в длинном контексте.",
      key: "Сюда вставь ключ, скопированный из личного кабинета — длинная строка, часто с == на конце.",
    },
  },
  ollama: {
    help: `<b>Ollama</b> — модель работает на твоём ПК, бесплатно и офлайн.<ol>` +
      `<li>Скачай с <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a>.</li>` +
      `<li>В терминале: <code>ollama pull llama3.1:8b</code> (скачается один раз).</li>` +
      `<li>Ключ не нужен — просто нажми «Проверить соединение».</li></ol>`,
    hints: {
      base: "Адрес ПК с Ollama; порт 11434 — стандартный, оставь как есть для локального ПК.",
      model: "Имя скачанной модели: сделал ollama pull llama3.1:8b — пиши сюда llama3.1:8b.",
      key: "Не нужен для локальной модели — оставь пустым.",
    },
  },
  lmstudio: {
    help: `<b>LM Studio</b> — десктоп-приложение: загрузил модель — получил API.<ol>` +
      `<li>Скачай с <a href="https://lmstudio.ai" target="_blank" rel="noopener">lmstudio.ai</a>, загрузи модель.</li>` +
      `<li>Вкладка «Local Server» → Start Server (порт 1234 по умолчанию).</li>` +
      `<li>Ключ не нужен.</li></ol>`,
    hints: {
      base: "http://localhost:1234/v1 — порт 1234 у LM Studio по умолчанию.",
      model: "Имя модели, загруженной в LM Studio.",
      key: "Не нужен — оставь пустым.",
    },
  },
  openai: {
    help: `<b>OpenAI</b> — платно.<ol>` +
      `<li>Создай ключ на <a href="https://platform.openai.com/api-keys" target="_blank" rel="noopener">platform.openai.com/api-keys</a>.</li>` +
      `<li>Вставь его в поле «API-ключ» ниже.</li></ol>` +
      `<span class="muted">Нужна привязанная карта / баланс.</span>`,
    hints: {
      base: "Оставь как есть — адрес API OpenAI.",
      model: "gpt-4o-mini — дёшево и быстро; gpt-4o — мощнее.",
      key: "Сюда вставь ключ, начинающийся на sk-.",
    },
  },
  yandexgpt: {
    help: `<b>YandexGPT</b> — через Yandex Cloud.<ol>` +
      `<li>Включи Foundation Models в консоли <a href="https://yandex.cloud" target="_blank" rel="noopener">Yandex Cloud</a>.</li>` +
      `<li>Создай API-ключ каталога и вставь его ниже.</li></ol>`,
    hints: {
      base: "Оставь как есть — адрес Yandex Foundation Models.",
      model: "yandexgpt/latest — свежая версия.",
      key: "API-ключ каталога Yandex Cloud.",
    },
  },
  "": {
    help: `<b>Любой OpenAI-совместимый API.</b> Base URL обычно заканчивается на <code>/v1</code>; имя модели — как в документации провайдера.`,
    hints: {
      base: "Адрес твоего API, обычно заканчивается на /v1.",
      model: "Имя модели как в документации провайдера.",
      key: "Ключ, если API требует; для локального оставь пустым.",
    },
  },
};

function renderProviderHelp() {
  const info = PROVIDER_INFO[els.setProvider.value] || PROVIDER_INFO[""];
  els.providerHelp.innerHTML = info.help;
  const h = info.hints || {};
  els.hintBase.textContent = h.base || "";
  els.hintModel.textContent = h.model || "";
  els.hintKey.textContent = h.key || "";
}

function openSettings() {
  els.settingsModal.hidden = false;
  els.testStatus.textContent = "";
  els.testStatus.className = "modal-status";
  els.curConn.textContent = "Текущее подключение: загружаю…";
  fetch("/api/settings")
    .then((r) => r.json())
    .then((s) => {
      els.setBaseUrl.value = s.llm_base_url || "";
      els.setModel.value = s.llm_model || "";
      els.setApiKey.value = "";
      els.setTemp.value = s.llm_temperature ?? 0.2;
      els.setTopK.value = s.top_k ?? 5;
      els.setProvider.value = presetFor(s.llm_base_url);
      renderProviderHelp();
      els.curConn.innerHTML =
        `Текущее подключение: <b>${escapeHtml(s.llm_model || "?")}</b> @ ` +
        `${escapeHtml(s.llm_base_url || "?")}` +
        (s.llm_api_key_set ? " · ключ задан" : " · без ключа");
      testConnection(); // автопроверка: пользователь сразу видит результат
    })
    .catch((e) => {
      els.curConn.textContent = "❌ Не удалось загрузить настройки: " + e.message;
    });
}

function closeSettings() { els.settingsModal.hidden = true; }

async function testConnection() {
  els.testStatus.className = "modal-status";
  els.testStatus.textContent = "⏳ Проверяю соединение…";
  try {
    const r = await fetch("/api/settings/test", { method: "POST" });
    const d = await r.json();
    if (d.ok) {
      els.testStatus.className = "modal-status ok";
      els.testStatus.textContent = `✅ Соединение есть! Модель ответила «${d.reply}» за ${d.latency_ms} мс`;
    } else {
      els.testStatus.className = "modal-status err";
      els.testStatus.textContent = `❌ ${d.reply}`;
    }
  } catch (e) {
    els.testStatus.className = "modal-status err";
    els.testStatus.textContent = `❌ Сервер недоступен: ${e.message}`;
  }
}

async function saveSettings() {
  const body = {
    llm_base_url: els.setBaseUrl.value.trim() || null,
    llm_model: els.setModel.value.trim() || null,
    llm_api_key: els.setApiKey.value || null,
    llm_temperature: parseFloat(els.setTemp.value),
    top_k: parseInt(els.setTopK.value, 10),
  };
  try {
    const r = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) throw new Error((await r.json()).detail || `HTTP ${r.status}`);
    toast("💾 Настройки сохранены", "ok");
    closeSettings();
    await refreshStatus();          // обновить пилюли и карточку статуса
    const ok = await pingConn();     // и сразу проверить связь с моделью
    toast(ok ? "✅ Связь с моделью проверена: есть"
             : "❌ Настройки сохранены, но модель не отвечает — проверь подключение",
          ok ? "ok" : "err");
  } catch (e) {
    toast(`❌ Не сохранлось: ${e.message}`, "err");
  }
}

/* ---------------- Мобильное меню ---------------- */

function toggleSidebar(force) {
  const open = force ?? !els.sidebar.classList.contains("open");
  els.sidebar.classList.toggle("open", open);
  els.overlay.classList.toggle("show", open);
}

/* ---------------- Автовысота текстового поля ---------------- */

function autoGrow() {
  els.input.style.height = "auto";
  els.input.style.height = Math.min(els.input.scrollHeight, 180) + "px";
}

/* ---------------- Инициализация ---------------- */

function init() {
  els.composer.addEventListener("submit", onSubmit);
  els.input.addEventListener("input", autoGrow);
  els.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); els.composer.requestSubmit(); }
  });

  initUpload();

  els.menuBtn.addEventListener("click", () => toggleSidebar());
  els.overlay.addEventListener("click", () => toggleSidebar(false));

  els.openSettings.addEventListener("click", () => { toggleSidebar(false); openSettings(); });
  els.cancelSettings.addEventListener("click", closeSettings);
  els.testConn.addEventListener("click", testConnection);
  els.saveSettings.addEventListener("click", saveSettings);
  els.setProvider.addEventListener("change", () => {
    const p = PRESETS[els.setProvider.value];
    if (!p) return;
    if (p.base) els.setBaseUrl.value = p.base;
    if (p.model) els.setModel.value = p.model;
    renderProviderHelp();
  });
  els.settingsModal.addEventListener("click", (e) => { if (e.target === els.settingsModal) closeSettings(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSettings(); });

  refreshStatus();
  pingConn();
  setInterval(refreshStatus, 30000); // обновлять счётчик чанков раз в 30 секунд
}

init();