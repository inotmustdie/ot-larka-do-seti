import { money } from "../format";
import type { GameState } from "../types";

export type Tab = "store" | "supply" | "auto" | "analytics";

const TABS: { id: Tab; label: string }[] = [
  { id: "store", label: "Магазин" },
  { id: "supply", label: "Закупка" },
  { id: "auto", label: "Автоматизация" },
  { id: "analytics", label: "Аналитика" },
];

export function Header({
  state,
  tab,
  onTab,
  onReset,
}: {
  state: GameState;
  tab: Tab;
  onTab: (tab: Tab) => void;
  onReset: () => void;
}) {
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="brand">
          <div className="brand-mark">🏪</div>
          <div>
            <div className="brand-title">От ларька до сети</div>
            <div className="brand-sub">симулятор магазина</div>
          </div>
        </div>

        <div className="stats">
          <div className="stat">
            <div className="stat-label">День</div>
            <div className="stat-value num">{state.day}</div>
          </div>
          <div className="stat">
            <div className="stat-label">В кассах</div>
            <div className="stat-value num">{money(state.cash_total_cents)}</div>
          </div>
          <div className="stat">
            <div className="stat-label">В кармане</div>
            <div className="stat-value num">{money(state.pocket_cents)}</div>
          </div>
          <div className="stat">
            <div className="stat-label">Выручка за день</div>
            <div className="stat-value num">{money(state.revenue_today_cents)}</div>
          </div>
        </div>

        <button className="btn btn-sm" onClick={onReset} title="Начать игру заново">
          ↺ Сброс
        </button>
      </div>

      <nav className="tabs" aria-label="Разделы">
        {TABS.map((item) => (
          <button
            key={item.id}
            className={`tab ${tab === item.id ? "active" : ""}`}
            onClick={() => onTab(item.id)}
          >
            {item.label}
            {item.id === "auto" && state.rules.length > 0 && (
              <span className="tab-count">{state.rules.length}</span>
            )}
          </button>
        ))}
      </nav>
    </header>
  );
}
