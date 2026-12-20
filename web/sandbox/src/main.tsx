// The page: React draws it (App.tsx), then sandbox.ts runs it. The stylesheet: Tailwind and the
// colours (index.css), then the Sandbox's own (style.css).

import "./index.css";
import "./style.css";

import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";

import { App } from "./App";

const root = createRoot(document.getElementById("root")!);
// drawn before sandbox.ts looks for its elements
flushSync(() => root.render(<App />));
void import("./sandbox");
