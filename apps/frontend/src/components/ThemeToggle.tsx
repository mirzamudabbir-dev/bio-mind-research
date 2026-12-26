import { useEffect, useState } from "react";

type Scheme = "system" | "dark" | "light";

const STORAGE_KEY = "biomind-color-scheme";

function readInitialScheme(): Scheme {
  try {
    const val = window.localStorage.getItem(STORAGE_KEY);
    if (val === "dark" || val === "light") return val;
  } catch {
    // ignore storage access issues
  }
  return "system";
}

function getSystemScheme(): "dark" | "light" {
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

function applyScheme(scheme: Scheme) {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
  if (meta) {
    meta.content = scheme === "system" ? "dark light" : scheme;
  }
}

export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const [scheme, setScheme] = useState<Scheme>(() => readInitialScheme());
  const [sysScheme, setSysScheme] = useState<"dark" | "light">(() => getSystemScheme());

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = () => setSysScheme(mq.matches ? "light" : "dark");
    mq.addEventListener("change", onChange);

    const onStorage = (e: StorageEvent) => {
      if (e.key === STORAGE_KEY) {
        const next = e.newValue === "dark" || e.newValue === "light" ? e.newValue : "system";
        setScheme(next);
        applyScheme(next);
      }
    };
    window.addEventListener("storage", onStorage);
    return () => {
      mq.removeEventListener("change", onChange);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const rendered: "dark" | "light" = scheme === "system" ? sysScheme : scheme;

  const handleToggle = () => {
    const target: "dark" | "light" = rendered === "dark" ? "light" : "dark";
    const next: Scheme = target === sysScheme ? "system" : target;
    setScheme(next);
    applyScheme(next);
    try {
      if (next === "system") {
        window.localStorage.removeItem(STORAGE_KEY);
      } else {
        window.localStorage.setItem(STORAGE_KEY, next);
      }
    } catch {
      // ignore storage failure
    }
  };

  return (
    <button
      type="button"
      onClick={handleToggle}
      aria-label={`Switch to ${rendered === "dark" ? "light" : "dark"} theme`}
      title={`Theme: ${scheme === "system" ? `System (${sysScheme})` : scheme}`}
      className={`bm-btn-secondary inline-flex cursor-pointer items-center justify-center gap-2 rounded-lg text-xs font-medium ${
        compact ? "p-2" : "px-2.5 py-1.5"
      }`}
    >
      {rendered === "dark" ? (
        <svg className="size-4 text-brand" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="12" cy="12" r="4" />
          <path strokeLinecap="round" d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41" />
        </svg>
      ) : (
        <svg className="size-4 text-brand" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79Z" />
        </svg>
      )}
      {!compact && <span>{rendered === "dark" ? "Light" : "Dark"}</span>}
    </button>
  );
}
