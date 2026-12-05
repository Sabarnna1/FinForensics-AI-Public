import type { ReactNode } from "react";

const paths: Record<string, ReactNode> = {
  logo: <><path d="M3 15h3l3-7 3 10 3-6h6"/><path opacity=".55" d="M3 4h18v16H3z"/></>,
  grid: <><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
  building: <path d="M3 21h18M6 21V4h12v17M10 8h.01M14 8h.01M10 12h.01M14 12h.01M10 16h.01M14 16h.01"/>,
  activity: <path d="M3 18 9 12l4 3 8-9M15 6h6v6"/>,
  layers: <path d="m12 3 9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/>,
  flask: <path d="M9 3h6m-5 0v7l-6 9a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2l-6-9V3M7 15h10"/>,
  upload: <path d="M12 16V3m-5 5 5-5 5 5M4 16v4h16v-4"/>,
  download: <path d="M12 3v13m-5-5 5 5 5-5M4 16v4h16v-4"/>,
  search: <><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></>,
  alert: <path d="M10.5 4 3 18a1 1 0 0 0 1 2h16a1 1 0 0 0 1-2L13.5 4a1.7 1.7 0 0 0-3 0ZM12 9v4m0 3h.01"/>,
  flag: <path d="M5 21V4m0 1c6-5 8 5 14 0v10c-6 5-8-5-14 0"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  chevron: <path d="m9 6 6 6-6 6"/>,
  down: <path d="m6 9 6 6 6-6"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  chart: <path d="M4 4v16h16M8 15l4-4 3 2 5-7"/>,
  check: <path d="m5 12 4 4L19 6"/>,
};

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}
