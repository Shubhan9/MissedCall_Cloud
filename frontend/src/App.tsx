import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import { Experience } from "@/views/Experience";
import { ScamRadar } from "@/views/ScamRadar";
import { TechImpact, type TechTab } from "@/views/TechImpact";
import { useHealth } from "@/lib/queries";
import { isLiveAwsConfigured } from "@/lib/api";

type Tab = "experience" | "scam-radar" | "tech-impact";
const TABS: { id: Tab; label: string }[] = [
  { id: "experience", label: "Experience" },
  { id: "scam-radar", label: "Scam Radar" },
  { id: "tech-impact", label: "Tech & Impact" },
];
const TECH_TABS: TechTab[] = ["architecture", "impact", "trust"];

function readHash(): { tab: Tab; tech: TechTab } {
  const [tab, sub] = window.location.hash.replace(/^#/, "").split("/");
  return {
    tab: TABS.some((t) => t.id === tab) ? (tab as Tab) : "experience",
    tech: TECH_TABS.includes(sub as TechTab) ? (sub as TechTab) : "architecture",
  };
}

export default function App() {
  const [route, setRoute] = useState(readHash);
  useEffect(() => {
    const on = () => setRoute(readHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => { window.scrollTo({ top: 0 }); }, [route.tab]);

  const go = (tab: Tab, tech?: TechTab) => {
    window.location.hash = tab === "tech-impact" ? `${tab}/${tech ?? route.tech}` : tab;
  };

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <a className="wordmark" href="#experience">MissedCall Cloud</a>
          <nav className="tabs" aria-label="Sections">
            {TABS.map((t) => (
              <a key={t.id} href={t.id === "tech-impact" ? `#${t.id}/${route.tech}` : `#${t.id}`}
                className={route.tab === t.id ? "selected" : undefined} aria-current={route.tab === t.id ? "page" : undefined}>
                {t.label}
              </a>
            ))}
          </nav>
          <Health />
          <ThemeToggle />
        </div>
      </header>
      <main className="main">
        {route.tab === "experience" && <Experience />}
        {route.tab === "scam-radar" && <ScamRadar />}
        {route.tab === "tech-impact" && <TechImpact tab={route.tech} onTab={(t) => go("tech-impact", t)} />}
      </main>
      <footer className="footer mono">
        <span>Techfest IIT Bombay · Campus to Cloud · AWS ap-south-1</span>
        <span>Any phone. No internet.</span>
      </footer>
    </div>
  );
}

function Health() {
  const health = useHealth();
  const ok = isLiveAwsConfigured && health.data?.status === "ok";
  const label = !isLiveAwsConfigured ? "No API configured" : health.isLoading ? "Checking AWS…" : ok ? "AWS connected" : "AWS unreachable";
  return (
    <span className={`health mono ${ok ? "ok" : health.isLoading ? "" : "bad"}`} role="status">
      <i aria-hidden />{label}
    </span>
  );
}

type Theme = "light" | "dark";
function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem("mcc-theme") as Theme) || "light");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("mcc-theme", theme);
  }, [theme]);
  const next = theme === "light" ? "dark" : "light";
  return (
    <button type="button" className="icon-btn theme-btn" aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`}
      onClick={() => setTheme(next)}>
      {theme === "light" ? <Moon size={18} strokeWidth={1.5} /> : <Sun size={18} strokeWidth={1.5} />}
    </button>
  );
}
