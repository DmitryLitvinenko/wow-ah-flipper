import { Lang } from "./i18n";

export function formatCopper(copper: number | null | undefined): string {
  if (copper === null || copper === undefined || Number.isNaN(copper)) return "—";
  const sign = copper < 0 ? "-" : "";
  const abs = Math.round(Math.abs(copper));
  const g = Math.floor(abs / 10000);
  const s = Math.floor((abs % 10000) / 100);
  const c = abs % 100;
  if (g > 0) return `${sign}${g}g ${String(s).padStart(2, "0")}s`;
  if (s > 0) return `${sign}${s}s ${String(c).padStart(2, "0")}c`;
  return `${sign}${c}c`;
}

export function formatVol(vol: number | null | undefined, lang: Lang = "ru"): string {
  const unit = lang === "ru" ? "/д" : "/d";
  if (!vol) return `0${unit}`;
  if (vol >= 1000) return `${(vol / 1000).toFixed(1)}k${unit}`;
  return `${Math.round(vol)}${unit}`;
}

export function formatLocalTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString("ru-RU", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  } catch {
    return iso;
  }
}

const WD_RU = ["Вс", "Пн", "Вт", "Ср", "Чт", "Пт", "Сб"];
const WD_EN = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function formatLocalShortDateTime(
  iso: string | null | undefined,
  lang: Lang = "ru"
): string {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    const wd = (lang === "ru" ? WD_RU : WD_EN)[d.getDay()] || "";
    const dd = String(d.getDate()).padStart(2, "0");
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mi = String(d.getMinutes()).padStart(2, "0");
    return `${wd} ${dd}.${mm} ${hh}:${mi}`;
  } catch {
    return iso;
  }
}
