import { useEffect, useState } from "react";
import { fetchBalance } from "../lib/api";
import { timeUntil } from "../lib/format";
import type { ProviderBalance } from "../types";

const POLL_MS = 60_000;

function barTone(percent: number): string {
  if (percent <= 20) return "bg-danger";
  if (percent <= 40) return "bg-warn";
  return "bg-accent";
}

export default function UsageBars() {
  const [balance, setBalance] = useState<ProviderBalance | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const data = await fetchBalance();
        if (!cancelled) setBalance(data);
      } catch {
        // keep the last known values
      }
    }

    void load();
    const timer = window.setInterval(load, POLL_MS);
    const onFocus = () => void load();
    window.addEventListener("focus", onFocus);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, []);

  if (!balance?.available || balance.bars.length === 0) return null;

  return (
    <div className="ml-auto hidden flex-col gap-1.5 sm:flex">
      {balance.bars.map((bar) => {
        const percent = Math.max(0, Math.min(100, bar.remaining_percent));
        const reset = timeUntil(bar.resets_at);
        return (
          <div
            key={bar.id}
            className="flex items-center gap-2"
            title={`${bar.label}: ${percent.toFixed(0)}% left${
              reset ? ` · resets in ${reset}` : ""
            }`}
          >
            <span className="w-12 text-right text-[9px] font-medium tracking-[0.12em] text-faint uppercase">
              {bar.label}
            </span>
            <div className="h-1.5 w-24 overflow-hidden rounded-full bg-hover">
              <div
                className={`h-full rounded-full transition-[width] duration-500 ${barTone(percent)}`}
                style={{ width: `${percent}%` }}
              />
            </div>
            <span
              className={`w-8 text-[10px] tabular-nums ${
                percent <= 20 ? "text-danger" : "text-muted"
              }`}
            >
              {percent.toFixed(0)}%
            </span>
          </div>
        );
      })}
    </div>
  );
}
