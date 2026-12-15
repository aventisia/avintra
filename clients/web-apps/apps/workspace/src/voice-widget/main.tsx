import React from "react";
import ReactDOM from "react-dom/client";

import { VoiceWidgetApp } from "./VoiceWidgetApp";
import "./voice-widget.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <VoiceWidgetApp />
  </React.StrictMode>,
);
