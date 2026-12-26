import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon, type IconName } from "./icons";

export type ToastTone = "success" | "info" | "warn" | "danger";

export interface ToastInput {
  title: string;
  detail?: string;
  tone?: ToastTone;
  action?: { label: string; onClick: () => void };
  durationMs?: number;
}

interface ToastItem extends ToastInput {
  id: string;
  tone: ToastTone;
}

interface ToastContextValue {
  toast: (input: ToastInput) => void;
  dismiss: (id: string) => void;
}

const ToastContext = createContext<ToastContextValue>({
  toast: () => {},
  dismiss: () => {},
});

const TONE_STYLES: Record<ToastTone, { bar: string; iconBg: string; icon: IconName }> = {
  success: {
    bar: "bg-success",
    iconBg: "border-success/35 bg-success/12 text-success",
    icon: "check",
  },
  info: {
    bar: "bg-accent",
    iconBg: "border-accent/35 bg-accent-soft text-accent",
    icon: "info",
  },
  warn: {
    bar: "bg-warn",
    iconBg: "border-warn/35 bg-warn/12 text-warn",
    icon: "alert",
  },
  danger: {
    bar: "bg-danger",
    iconBg: "border-danger/35 bg-danger/12 text-danger",
    icon: "alert",
  },
};

const MAX_TOASTS = 4;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const timersRef = useRef<Map<string, number>>(new Map());

  const dismiss = useCallback((id: string) => {
    const timer = timersRef.current.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const toast = useCallback(
    (input: ToastInput) => {
      const id = crypto.randomUUID();
      const tone = input.tone ?? "info";
      const duration = input.durationMs ?? (tone === "danger" ? 5500 : 3400);
      setItems((prev) => [...prev.slice(-(MAX_TOASTS - 1)), { ...input, id, tone }]);
      const timer = window.setTimeout(() => {
        timersRef.current.delete(id);
        setItems((prev) => prev.filter((item) => item.id !== id));
      }, duration);
      timersRef.current.set(id, timer);
    },
    [],
  );

  const value = useMemo<ToastContextValue>(() => ({ toast, dismiss }), [toast, dismiss]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        aria-label="Notifications"
        className="pointer-events-none fixed right-4 bottom-4 z-[80] flex w-[min(92vw,360px)] flex-col gap-2"
      >
        {items.map((item) => {
          const style = TONE_STYLES[item.tone];
          return (
            <div
              key={item.id}
              role={item.tone === "danger" ? "alert" : "status"}
              className="ops-card animate-toast-in pointer-events-auto relative flex items-start gap-2.5 overflow-hidden rounded-xl border border-line-strong bg-card/95 px-3 py-2.5 shadow-card backdrop-blur-xl"
            >
              <span className={`absolute inset-y-0 left-0 w-[3px] ${style.bar}`} aria-hidden="true" />
              <span
                className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${style.iconBg}`}
              >
                <Icon name={style.icon} className="h-3 w-3" strokeWidth={2.2} />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold text-ink">{item.title}</p>
                {item.detail && (
                  <p className="mt-0.5 line-clamp-2 text-[11px] leading-4 text-muted">
                    {item.detail}
                  </p>
                )}
                {item.action && (
                  <button
                    type="button"
                    onClick={() => {
                      item.action?.onClick();
                      dismiss(item.id);
                    }}
                    className="mt-1.5 font-mono text-[10.5px] font-medium text-accent hover:underline"
                  >
                    {item.action.label}
                  </button>
                )}
              </div>
              <button
                type="button"
                onClick={() => dismiss(item.id)}
                className="rounded-md p-0.5 text-faint transition-colors hover:bg-hover hover:text-ink"
                aria-label="Dismiss notification"
              >
                <Icon name="x" className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  return useContext(ToastContext);
}
