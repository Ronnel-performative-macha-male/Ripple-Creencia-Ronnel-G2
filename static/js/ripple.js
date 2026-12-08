/* Ripple UI behaviour: password reveal + auth tagline carousel. */
(function () {
  "use strict";

  // Show / hide password. Works for any button with [data-toggle-password].
  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-toggle-password]");
    if (!btn) return;
    var input = btn.closest(".input-wrap").querySelector("input");
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    btn.setAttribute("aria-pressed", String(show));
    btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });

  // Tagline carousel on the login / register art panel.
  var root = document.querySelector("[data-slider]");
  if (!root) return;
  var slides = root.querySelectorAll(".slide");
  var dots = root.querySelectorAll(".dot");
  var index = 0;
  var timer = null;

  function show(i) {
    index = (i + slides.length) % slides.length;
    slides.forEach(function (s, n) { s.classList.toggle("is-active", n === index); });
    dots.forEach(function (d, n) {
      d.classList.toggle("is-active", n === index);
      d.setAttribute("aria-current", n === index ? "true" : "false");
    });
  }
  function start() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    stop();
    timer = setInterval(function () { show(index + 1); }, 5000);
  }
  function stop() { if (timer) { clearInterval(timer); timer = null; } }

  dots.forEach(function (d, n) {
    d.addEventListener("click", function () { show(n); start(); });
  });
  show(0);
  start();
})();

// Chat: poll for new messages, and confirm risky actions. Pages work without JavaScript.
(function () {
  "use strict";

  document.addEventListener("submit", function (event) {
    var msg = event.target.getAttribute && event.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) event.preventDefault();
  });

  var thread = document.getElementById("chat-thread");
  if (!thread) return;
  thread.scrollTop = thread.scrollHeight;
  var lastId = parseInt(thread.getAttribute("data-last-id"), 10) || 0;
  var active = thread.getAttribute("data-active") === "1";
  var url = thread.getAttribute("data-poll-url");
  var busy = false;

  function bubble(m) {
    var wrap = document.createElement("div");
    wrap.className = "bubble " + (m.mine ? "mine" : "theirs");
    wrap.setAttribute("data-id", m.id);
    var text = document.createElement("div");
    text.className = "bubble-text";
    text.textContent = m.content; // textContent: message text is never treated as HTML
    var meta = document.createElement("div");
    meta.className = "bubble-meta";
    meta.appendChild(document.createTextNode(m.time));
    if (!m.mine && m.report_url) {
      meta.appendChild(document.createTextNode(" · "));
      var a = document.createElement("a");
      a.href = m.report_url;
      a.textContent = "Report";
      meta.appendChild(a);
    }
    wrap.appendChild(text);
    wrap.appendChild(meta);
    return wrap;
  }

  function tick() {
    if (busy || document.hidden) return;
    busy = true;
    fetch(url + "?after=" + lastId, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        if (data.messages.length) {
          var stick = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80;
          var empty = thread.querySelector(".chat-empty");
          if (empty) empty.remove();
          data.messages.forEach(function (m) {
            if (thread.querySelector('[data-id="' + m.id + '"]')) return;
            thread.appendChild(bubble(m));
            lastId = Math.max(lastId, m.id);
          });
          if (stick) thread.scrollTop = thread.scrollHeight;
        }
        if (active && !data.active) window.location.reload(); // partner ended or blocked
      })
      .catch(function () {})
      .then(function () { busy = false; });
  }

  if (active) setInterval(tick, 4000);
})();
