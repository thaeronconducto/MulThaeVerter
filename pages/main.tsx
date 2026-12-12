import React from "react";
import { createRoot } from "react-dom/client";
import BrowserWorkspace from "../web/src/browser/BrowserWorkspace";
import "../web/src/style.css";
createRoot(document.getElementById("root")!).render(<BrowserWorkspace />);
