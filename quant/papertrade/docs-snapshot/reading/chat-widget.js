/* papertrade 对照阅读 · 页内问答组件
 * 自包含：注入自己的样式、右下角浮动按钮、问答面板。
 * 提问时自动携带"本页左栏原文+译文"作为上下文。
 * API 配置存 localStorage（key 不进代码、不进 git）。
 * 若浏览器直连 API 报 CORS 错误，用同目录 llm-proxy.py 做本地代理。
 */
(() => {
  'use strict';

  /* ---------- 配置存取（file:// 下 localStorage 可能受限，降级为会话内存） ---------- */
  const STORE_KEY = 'pt-reading-llm-config';
  let memConfig = null;
  const loadConfig = () => {
    try { return JSON.parse(localStorage.getItem(STORE_KEY)) || null; }
    catch { return memConfig; }
  };
  const saveConfig = (cfg) => {
    memConfig = cfg;
    try { localStorage.setItem(STORE_KEY, JSON.stringify(cfg)); } catch { /* file:// 降级 */ }
  };

  /* ---------- 样式注入（不碰页面已有 <style>） ---------- */
  const css = document.createElement('style');
  css.textContent = `
    .back-link { color: #3a6ea5; text-decoration: none; font-size: 13px; font-weight: 600; }
    .back-link:hover { text-decoration: underline; }
    #pt-chat-fab {
      position: fixed; right: 22px; bottom: 22px; z-index: 9999;
      width: 52px; height: 52px; border-radius: 50%; border: none; cursor: pointer;
      background: #2d5f3a; color: #fff; font-size: 24px; line-height: 52px; text-align: center;
      box-shadow: 0 4px 14px rgba(0,0,0,.25);
    }
    #pt-chat-panel {
      position: fixed; right: 22px; bottom: 86px; z-index: 9999;
      width: 420px; max-width: calc(100vw - 44px); height: 70vh;
      background: #fffdf9; border: 1px solid #e4ddd2; border-radius: 12px;
      box-shadow: 0 8px 30px rgba(0,0,0,.18);
      display: none; flex-direction: column; overflow: hidden;
      font: 14px/1.6 "Segoe UI", "Microsoft YaHei", system-ui, sans-serif;
    }
    #pt-chat-panel.open { display: flex; }
    .pt-chat-head {
      display: flex; align-items: center; gap: 8px;
      padding: 10px 14px; border-bottom: 1px solid #e4ddd2; background: #f7f3ec;
    }
    .pt-chat-head b { flex: 1; font-size: 14px; }
    .pt-chat-head button {
      border: 1px solid #d8d0c2; background: #fff; border-radius: 6px;
      padding: 2px 9px; cursor: pointer; font-size: 12.5px;
    }
    #pt-chat-msgs { flex: 1; overflow-y: auto; padding: 12px 14px; }
    .pt-msg { margin-bottom: 10px; white-space: pre-wrap; word-break: break-word; }
    .pt-msg.user { text-align: right; }
    .pt-msg.user span {
      display: inline-block; text-align: left; background: #dcead9; border-radius: 10px;
      padding: 7px 11px; max-width: 88%;
    }
    .pt-msg.ai span {
      display: inline-block; text-align: left; background: #f3efe7; border-radius: 10px;
      padding: 7px 11px; max-width: 94%;
    }
    .pt-msg.err span { background: #f7e3e3; color: #8b2020; }
    .pt-chat-input { display: flex; gap: 8px; padding: 10px 12px; border-top: 1px solid #e4ddd2; }
    #pt-chat-text {
      flex: 1; resize: none; height: 58px; border: 1px solid #d8d0c2; border-radius: 8px;
      padding: 7px 10px; font: inherit;
    }
    #pt-chat-send {
      align-self: flex-end; border: none; background: #2d5f3a; color: #fff;
      border-radius: 8px; padding: 8px 16px; cursor: pointer; font-size: 14px;
    }
    #pt-chat-send:disabled { background: #9db6a3; }
    #pt-chat-sel { font-size: 12px; color: #6f675c; padding: 0 14px 6px; }
    #pt-chat-setup {
      display: none; padding: 10px 14px; border-bottom: 1px solid #e4ddd2; background: #faf6ee;
      font-size: 13px;
    }
    #pt-chat-setup.open { display: block; }
    #pt-chat-setup label { display: block; margin: 6px 0 2px; color: #6f675c; }
    #pt-chat-setup input {
      width: 100%; box-sizing: border-box; border: 1px solid #d8d0c2; border-radius: 6px;
      padding: 5px 8px; font: 13px "IBM Plex Mono", Consolas, monospace;
    }
    #pt-chat-setup .save {
      margin-top: 8px; border: none; background: #2d5f3a; color: #fff;
      border-radius: 6px; padding: 5px 14px; cursor: pointer;
    }
  `;
  document.head.appendChild(css);

  /* ---------- 页首 + 页尾返回目录链接（index 页不加） ---------- */
  const isIndex = location.pathname.endsWith('index.html');
  if (!isIndex) {
    const backHTML = '<a class="back-link" href="index.html">← 返回目录</a>';
    const sub = document.querySelector('header.top .sub');
    if (sub && !sub.parentNode.querySelector('.back-link')) {
      const back = document.createElement('div');
      back.innerHTML = backHTML;
      sub.parentNode.insertBefore(back, sub.nextSibling);
    }
    const wrap = document.querySelector('.wrap');
    if (wrap && !document.querySelector('.pt-back-footer')) {
      const foot = document.createElement('div');
      foot.className = 'pt-back-footer';
      foot.style.cssText = 'text-align:center;padding:26px 0 60px;';
      foot.innerHTML = `<a class="back-link" href="index.html" style="font-size:15px;">← 返回目录</a>`;
      wrap.insertAdjacentElement('afterend', foot);
    }
  }

  /* ---------- 本页上下文：左栏原文+译文 ---------- */
  const pageContext = () => {
    const el = document.querySelector('.col.left .original');
    const text = el ? el.innerText.trim() : document.body.innerText.slice(0, 6000);
    const title = document.querySelector('header.top h1')?.textContent || document.title;
    return `【当前页面：${title}】\n${text.slice(0, 14000)}`;
  };

  /* ---------- 面板 DOM ---------- */
  const fab = document.createElement('button');
  fab.id = 'pt-chat-fab'; fab.textContent = '💬'; fab.title = '针对本页内容提问';
  const panel = document.createElement('div');
  panel.id = 'pt-chat-panel';
  panel.innerHTML = `
    <div class="pt-chat-head">
      <b>本页问答</b>
      <button data-act="setup">设置</button>
      <button data-act="clear">清空</button>
      <button data-act="close">×</button>
    </div>
    <div id="pt-chat-setup"></div>
    <div id="pt-chat-sel"></div>
    <div id="pt-chat-msgs"><div class="pt-msg ai"><span>针对本页内容提问（提问时若页面上选中了文字，将一并作为上下文）。</span></div></div>
    <div class="pt-chat-input">
      <textarea id="pt-chat-text" placeholder="问点什么都行，例如：这一节说的 deadband 到底怎么算？"></textarea>
      <button id="pt-chat-send">发送</button>
    </div>`;
  document.body.appendChild(fab);
  document.body.appendChild(panel);

  const $ = (sel) => panel.querySelector(sel);
  const msgs = $('#pt-chat-msgs'), input = $('#pt-chat-text'), sendBtn = $('#pt-chat-send');
  const setup = $('#pt-chat-setup'), selInfo = $('#pt-chat-sel');
  const history = [];   // 本页会话历史（切页即弃）

  const toggle = () => panel.classList.toggle('open');
  fab.addEventListener('click', toggle);
  panel.addEventListener('click', (e) => {
    const act = e.target.dataset?.act;
    if (act === 'close') panel.classList.remove('open');
    if (act === 'clear') { history.length = 0; msgs.innerHTML = '<div class="pt-msg ai"><span>已清空。</span></div>'; }
    if (act === 'setup') renderSetup();
  });

  /* ---------- 设置界面 ---------- */
  function renderSetup() {
    const cfg = loadConfig() || {};
    setup.classList.toggle('open');
    setup.innerHTML = `
      <label>接口地址（OpenAI 兼容，含版本路径）</label>
      <input id="cfg-base" placeholder="https://open.bigmodel.cn/api/paas/v4" value="${cfg.base || ''}">
      <label>API Key（只存在本浏览器 localStorage，不进代码）</label>
      <input id="cfg-key" type="password" placeholder="sk-..." value="${cfg.key || ''}">
      <label>模型名</label>
      <input id="cfg-model" placeholder="glm-4-flash / glm-4.7 / deepseek-chat ..." value="${cfg.model || ''}">
      <button class="save" id="cfg-save">保存</button>
      <div style="margin-top:6px;color:#6f675c;">直连报 CORS 错误时：运行同目录 <code>llm-proxy.py</code>，并把接口地址改为 <code>http://127.0.0.1:8787/v4</code></div>`;
    $('#cfg-save').addEventListener('click', () => {
      saveConfig({ base: $('#cfg-base').value.trim(), key: $('#cfg-key').value.trim(), model: $('#cfg-model').value.trim() });
      setup.classList.remove('open');
      appendMsg('ai', '配置已保存。');
    });
  }

  /* ---------- 消息渲染 ---------- */
  function appendMsg(role, text) {
    const div = document.createElement('div');
    div.className = `pt-msg ${role}`;
    const span = document.createElement('span');
    span.textContent = text;
    div.appendChild(span);
    msgs.appendChild(div);
    msgs.scrollTop = msgs.scrollHeight;
    return span;
  }

  /* ---------- 选中文字提示 ---------- */
  document.addEventListener('selectionchange', () => {
    const sel = String(window.getSelection()).trim();
    selInfo.textContent = sel ? `将附带你选中的 ${sel.length} 字："${sel.slice(0, 40)}..."` : '';
  });

  /* ---------- 发送 ---------- */
  async function ask() {
    const question = input.value.trim();
    if (!question) return;
    const cfg = loadConfig();
    if (!cfg?.base || !cfg?.key || !cfg?.model) {
      renderSetup();
      appendMsg('err', '请先填写接口地址、API Key 和模型名（保存在本浏览器，不上传）。');
      return;
    }
    input.value = '';
    appendMsg('user', question);
    sendBtn.disabled = true;
    const aiSpan = appendMsg('ai', '思考中…');
    const selection = String(window.getSelection()).trim();
    const userContent = selection
      ? `（用户在页面上选中了这段文字："""${selection.slice(0, 1500)}"""）\n\n${question}`
      : question;
    try {
      const resp = await fetch(cfg.base.replace(/\/$/, '') + '/chat/completions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${cfg.key}` },
        body: JSON.stringify({
          model: cfg.model,
          messages: [
            { role: 'system', content: '你是 papertrade 官方文档的阅读助教。下面的【当前页面】是用户正在阅读的完整内容（英文原文+中文译文）。请只基于这些内容、用简体中文、通俗地回答用户问题；超出本页内容的问题请直说本页没有覆盖。回答用分点，重点清楚。\n\n' + pageContext() },
            ...history,
            { role: 'user', content: userContent },
          ],
          temperature: 0.3,
        }),
      });
      if (!resp.ok) {
        const body = await resp.text();
        throw new Error(`HTTP ${resp.status}：${body.slice(0, 300)}`);
      }
      const data = await resp.json();
      const answer = data.choices?.[0]?.message?.content?.trim() || '(空回复)';
      aiSpan.textContent = answer;
      history.push({ role: 'user', content: userContent }, { role: 'assistant', content: answer });
      if (history.length > 12) history.splice(0, 2);   // 控制上下文长度，只保留最近 6 轮
    } catch (err) {
      aiSpan.textContent = `请求失败：${err.message}\n\n常见原因：① Key/地址/模型名不对；② 浏览器直连被 CORS 拦截——运行同目录 llm-proxy.py 并把接口地址改为 http://127.0.0.1:8787/v4`;
      aiSpan.parentNode.classList.add('err');
    } finally {
      sendBtn.disabled = false;
      msgs.scrollTop = msgs.scrollHeight;
    }
  }
  sendBtn.addEventListener('click', ask);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(); }
  });
})();
