import { createRoot } from "react-dom/client";
import { Island } from "./island";
import { Workspace } from "./workspace";
import "./style.css";
import "./workbench.css";
import "./progress.css";
import "./settings.css";
import "./coach.css";

const island = location.pathname.replace(/\/$/, "").endsWith("/island");
if (island) document.documentElement.dataset.surface = "island";

createRoot(document.querySelector("#root")!).render(island ? <Island /> : <Workspace />);
