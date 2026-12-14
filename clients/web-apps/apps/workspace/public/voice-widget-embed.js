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
      "  display: none;",
      "}",
      ".panel[data-open='true'] { display: block; }",
      ".panel iframe { width: 100%; height: 100%; border: 0; display: block; }",
      "@media (max-width: 520px) {",
      "  .panel {",
      "    inset: 12px;",
      "    width: auto;",
      "    height: auto;",
      "    border-radius: 14px;",
      "  }",
      "  .launcher { bottom: 16px; " + position + ": 16px; }",
      "}",
      "@media (prefers-reduced-motion: reduce) {",
      "  .launcher { transition: none; }",
      "}",
    ].join("\n");

    var panel = document.createElement("div");
    panel.className = "panel";
    panel.setAttribute("data-open", "false");

    var launcher = document.createElement("button");
    launcher.type = "button";
    launcher.className = "launcher";
    launcher.setAttribute("aria-label", label);
    launcher.setAttribute("aria-expanded", "false");
    launcher.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>';

    var iconOpen = launcher.innerHTML;
    var iconClose =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
    var iframe = null;

    function isOpen() {
      return panel.getAttribute("data-open") === "true";
    }

    function setOpen(open) {
      if (open && !iframe) {
        iframe = document.createElement("iframe");
        iframe.title = title;
        iframe.allow = "microphone; autoplay";
        iframe.src = pageUrl.toString();
        panel.appendChild(iframe);
      }
      panel.setAttribute("data-open", String(open));
      launcher.setAttribute("aria-expanded", String(open));
      launcher.setAttribute("aria-label", open ? "Close voice assistant" : label);
      launcher.innerHTML = open ? iconClose : iconOpen;
    }

    launcher.addEventListener("click", function () {
      setOpen(!isOpen());
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && isOpen()) setOpen(false);
    });

    window.addEventListener("message", function (event) {
      if (!iframe || event.source !== iframe.contentWindow) return;
      if (event.origin !== expectedOrigin) return;
      if (event.data && event.data.type === "avintra-voice-widget:close") setOpen(false);
    });

    shadow.appendChild(style);
    shadow.appendChild(panel);
    shadow.appendChild(launcher);
    document.body.appendChild(host);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount, { once: true });
  } else {
    mount();
  }
})();
