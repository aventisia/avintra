(function () {
  "use strict";

  var script =
    document.currentScript || document.querySelector("script[data-avintra-voice-widget]");
  if (!script || script.getAttribute("data-avintra-voice-widget-mounted") === "true") return;
  script.setAttribute("data-avintra-voice-widget-mounted", "true");

  var apiKey = (script.getAttribute("data-api-key") || "").trim();
  var tenantId = (script.getAttribute("data-tenant-id") || "").trim();
  if (!apiKey || !tenantId) {
    console.error("Avintra voice widget: data-api-key and data-tenant-id are required.");
    return;
  }

  var title = (script.getAttribute("data-title") || "").trim() || "Voice assistant";
  var label = (script.getAttribute("data-label") || "").trim() || "Open voice assistant";
  var position = script.getAttribute("data-position") === "left" ? "left" : "right";
  var variables = script.getAttribute("data-variables") || "";
  if (variables.length > 2048) {
    console.warn("Avintra voice widget: data-variables truncated to 2KB.");
    variables = variables.slice(0, 2048);
  }

  var pageUrl = new URL("voice-widget.html", script.src);
  var expectedOrigin = pageUrl.origin;
  pageUrl.hash = new URLSearchParams({
    apiKey: apiKey,
    tenantId: tenantId,
    origin: window.location.origin,
    title: title,
    variables: variables,
  }).toString();

  function mount() {
    var host = document.createElement("div");
    host.setAttribute("data-avintra-voice-widget-root", "");
    var shadow = host.attachShadow({ mode: "open" });

    var style = document.createElement("style");
    style.textContent = [
      ":host { all: initial; }",
      ".launcher, .panel { position: fixed; z-index: 2147483000; }",
      ".launcher {",
      "  bottom: 20px;",
      "  " + position + ": 20px;",
      "  width: 56px;",
      "  height: 56px;",
      "  border: 0;",
      "  border-radius: 999px;",
      "  display: grid;",
      "  place-items: center;",
      "  cursor: pointer;",
      "  color: #fff;",
      "  background: #4f46e5;",
      "  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.28);",
      "  transition: transform 120ms ease, background-color 120ms ease;",
      "}",
      ".launcher:hover { background: #4c3fd9; transform: translateY(-1px); }",
      ".launcher:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }",
      ".launcher svg { width: 24px; height: 24px; }",
      ".panel {",
      "  bottom: 88px;",
      "  " + position + ": 20px;",
      "  width: 380px;",
      "  height: min(600px, calc(100dvh - 108px));",
      "  border: 1px solid rgba(15, 23, 42, 0.12);",
      "  border-radius: 16px;",
      "  overflow: hidden;",
      "  background: #fff;",
      "  box-shadow: 0 24px 64px rgba(15, 23, 42, 0.3);",
      "  visibility: hidden;",
      "  pointer-events: none;",
      "}",
      ".panel[data-open='true'] { visibility: visible; pointer-events: auto; }",
      ".panel iframe {",
      "  position: absolute;",
      "  inset: 0;",
      "  z-index: 0;",
      "  width: 100%;",
      "  height: 100%;",
      "  border: 0;",
      "  display: block;",
      "  visibility: hidden;",
      "  pointer-events: none;",
      "}",
      ".panel[data-open='true'][data-ready='true'] iframe { visibility: visible; pointer-events: auto; }",
      ".panel-fallback {",
      "  position: absolute;",
      "  inset: 0;",
      "  z-index: 1;",
      "  display: flex;",
      "  flex-direction: column;",
      "  background: #fff;",
      "  color: #12111f;",
      '  font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;',
      "}",
      ".panel[data-ready='true'] .panel-fallback { display: none; }",
      ".fallback-header {",
      "  display: flex;",
      "  align-items: center;",
      "  gap: 10px;",
      "  padding: 12px 14px;",
      "  border-bottom: 1px solid #e5e5ea;",
      "}",
      ".fallback-icon {",
      "  display: grid;",
      "  place-items: center;",
      "  width: 34px;",
      "  height: 34px;",
      "  border-radius: 999px;",
      "  background: #e8e8fd;",
      "  color: #4c3fd9;",
      "}",
      ".fallback-icon svg { width: 17px; height: 17px; }",
      ".fallback-title { font-size: 14px; font-weight: 650; }",
      ".fallback-body {",
      "  flex: 1;",
      "  display: flex;",
      "  flex-direction: column;",
      "  align-items: center;",
      "  justify-content: center;",
      "  gap: 10px;",
      "  padding: 24px;",
      "  color: #62616e;",
      "  font-size: 13px;",
      "  text-align: center;",
      "}",
      ".fallback-spinner {",
      "  width: 18px;",
      "  height: 18px;",
      "  border: 2px solid #e5e5ea;",
      "  border-top-color: #4f46e5;",
      "  border-radius: 999px;",
      "  animation: avw-fallback-spin 0.8s linear infinite;",
      "}",
      "@keyframes avw-fallback-spin { to { transform: rotate(360deg); } }",
      "@media (prefers-color-scheme: dark) {",
      "  .panel { background: #111117; border-color: #22222b; }",
      "  .panel-fallback { background: #111117; color: #ededf2; }",
      "  .fallback-header { border-bottom-color: #22222b; }",
      "  .fallback-icon { background: #191832; color: #a9a9f4; }",
      "  .fallback-body { color: #8e8e99; }",
      "  .fallback-spinner { border-color: #22222b; border-top-color: #a9a9f4; }",
      "}",
      "@media (max-width: 520px) {",
      "  .panel {",
      "    inset: 12px 12px 84px;",
      "    width: auto;",
      "    height: auto;",
      "    border-radius: 14px;",
      "  }",
      "  .launcher { bottom: 16px; " + position + ": 16px; }",
      "}",
      "@media (prefers-reduced-motion: reduce) {",
      "  .launcher { transition: none; }",
      "  .fallback-spinner { animation: none; }",
      "}",
    ].join("\n");

    var panel = document.createElement("div");
    panel.className = "panel";
    panel.setAttribute("data-open", "false");
    panel.setAttribute("data-ready", "false");
    panel.setAttribute("aria-hidden", "true");

    var chatIcon =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>';
    var fallback = document.createElement("div");
    fallback.className = "panel-fallback";
    fallback.innerHTML =
      '<div class="fallback-header"><span class="fallback-icon" aria-hidden="true">' +
      chatIcon +
      '</span><span class="fallback-title"></span></div>' +
      '<div class="fallback-body"><span class="fallback-spinner" aria-hidden="true"></span>' +
      "<span>Preparing voice assistant…</span></div>";
    fallback.querySelector(".fallback-title").textContent = title;
    panel.appendChild(fallback);

    var launcher = document.createElement("button");
    launcher.type = "button";
    launcher.className = "launcher";
    launcher.setAttribute("aria-label", label);
    launcher.setAttribute("aria-expanded", "false");
    launcher.innerHTML = chatIcon;
    var iconOpen = launcher.innerHTML;
    var iconClose =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';

    var iframe = null;
    var frameReady = false;
    var warmScheduled = false;

    function isOpen() {
      return panel.getAttribute("data-open") === "true";
    }

    function sendToFrame(type) {
      if (!iframe || !iframe.contentWindow) return;
      try {
        iframe.contentWindow.postMessage({ type: type }, expectedOrigin);
      } catch (error) {
        // The frame may already be detached by the browser.
      }
    }

    function warmFrame() {
      if (iframe) return;
      var frame = document.createElement("iframe");
      frame.title = title;
      frame.allow = "microphone; autoplay";
      frame.src = pageUrl.toString();
      iframe = frame;
      frameReady = false;
      panel.setAttribute("data-ready", "false");
      frame.addEventListener("load", function () {
        if (iframe !== frame || frameReady) return;
        // IMPORTANT NOTE: a widget with invalid configuration still has to show its
        // setup message, even though it cannot post the origin-verified ready signal.
        window.setTimeout(function () {
          if (iframe === frame && !frameReady) panel.setAttribute("data-ready", "true");
        }, 150);
      });
      panel.appendChild(frame);
    }

    function scheduleWarm() {
      if (iframe || warmScheduled) return;
      if (navigator.connection && navigator.connection.saveData) return;
      warmScheduled = true;
      var run = function () {
        warmScheduled = false;
        if (!iframe) warmFrame();
      };
      if (typeof window.requestIdleCallback === "function") {
        window.requestIdleCallback(run, { timeout: 1500 });
      } else {
        window.setTimeout(run, 800);
      }
    }

    function releaseIframe() {
      var old = iframe;
      iframe = null;
      frameReady = false;
      panel.setAttribute("data-ready", "false");
      if (!old) return;
      try {
        if (old.contentWindow)
          old.contentWindow.postMessage({ type: "avintra-voice-widget:hide" }, expectedOrigin);
      } catch (error) {
        // The frame may already be detached by the browser.
      }
      // IMPORTANT NOTE: removing the frame is what stops an active call and its
      // microphone capture when the widget is hidden; the message gives the
      // widget a moment to end its backend session first.
      window.setTimeout(function () {
        if (old.parentNode) old.parentNode.removeChild(old);
        scheduleWarm();
      }, 200);
    }

    function setOpen(open) {
      if (open) {
        if (!iframe) warmFrame();
      } else if (iframe) {
        releaseIframe();
      }
      panel.setAttribute("data-open", String(open));
      panel.setAttribute("aria-hidden", String(!open));
      launcher.setAttribute("aria-expanded", String(open));
      launcher.setAttribute("aria-label", open ? "Close voice assistant" : label);
      launcher.innerHTML = open ? iconClose : iconOpen;
      if (open && frameReady) sendToFrame("avintra-voice-widget:open");
    }

    launcher.addEventListener("click", function () {
      setOpen(!isOpen());
    });

    ["pointerenter", "touchstart", "focus"].forEach(function (eventName) {
      launcher.addEventListener(
        eventName,
        function () {
          if (!isOpen()) warmFrame();
        },
        { once: true, passive: eventName !== "focus" },
      );
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && isOpen()) setOpen(false);
    });

    window.addEventListener("message", function (event) {
      if (!iframe || event.source !== iframe.contentWindow) return;
      if (event.origin !== expectedOrigin) return;
      var type = event.data && event.data.type;
      if (type === "avintra-voice-widget:ready") {
        frameReady = true;
        panel.setAttribute("data-ready", "true");
        if (isOpen()) sendToFrame("avintra-voice-widget:open");
      } else if (type === "avintra-voice-widget:close") {
        setOpen(false);
      }
    });

    shadow.appendChild(style);
    shadow.appendChild(panel);
    shadow.appendChild(launcher);
    document.body.appendChild(host);

    if (document.readyState === "complete") scheduleWarm();
    else window.addEventListener("load", scheduleWarm, { once: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount, { once: true });
  } else {
    mount();
  }
})();
