import React from "react";
import ReactDOM from "react-dom/client";

import "../index.css";
import { VoiceWidgetApp } from "./VoiceWidgetApp";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <VoiceWidgetApp />
  </React.StrictMode>,
);
