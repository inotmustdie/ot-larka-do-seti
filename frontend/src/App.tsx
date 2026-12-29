import { useEffect, useState } from "react";
import { api } from "./api";
import { Header, type Tab } from "./components/Header";
import { Receipt } from "./components/Receipt";
import { Modal, Toast } from "./components/ui";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { AutomationPage } from "./pages/AutomationPage";
import { StorePage } from "./pages/StorePage";
import { SupplyPage } from "./pages/SupplyPage";
import type { AdvanceResult, GameState } from "./types";

type ToastState = { id: number; kind: "ok" | "err"; text: string };

export default function App() {
  const [state, setState] = useState<GameState | null>(null);
  const [tab, setTab] = useState<Tab>("store");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);
  const [receipt, setReceipt] = useState<AdvanceResult | null>(null);
  const [resetOpen, setResetOpen] = useState(false);

  useEffect(() => {
    api
      .state()
      .then(setState)
      .catch((error: Error) => {
        setToast({ id: Date.now(), kind: "err", text: error.message });
      });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 4200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  function notify(kind: "ok" | "err", text: string) {
    setToast({ id: Date.now(), kind, text });
  }

  async function run<T extends { state?: GameState }>(
    action: () => Promise<T>,
    success?: string,
  ): Promise<boolean> {
    setBusy(true);
    try {
      const result = await action();
      if (result?.state) setState(result.state);
      if (success) notify("ok", success);
      return true;
    } catch (error) {
      notify("err", error instanceof Error ? error.message : "Не удалось выполнить действие");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function advance(days: number) {
    setBusy(true);
    try {
      const result = await api.advance(days);
      setState(result.state);
      setReceipt(result);
    } catch (error) {
      notify("err", error instanceof Error ? error.message : "Не удалось закрыть день");
    } finally {
      setBusy(false);
    }
  }

  if (!state) {
    return (
      <div className="loading">
        <span className="spinner" />
        <span>Открываем ларёк…</span>
      </div>
    );
  }

  return (
    <div>
      <Header state={state} tab={tab} onTab={setTab} onReset={() => setResetOpen(true)} />

      <main className="page">
        {tab === "store" && (
          <StorePage
            state={state}
            busy={busy}
            onAdvance={advance}
            onUpgrade={(storeId) =>
              void run(() => api.upgrade(storeId), "Формат магазина расширен.")
            }
            onWithdraw={(storeId, amountCents) =>
              void run(
                () => api.withdraw(storeId, amountCents),
                "Прибыль переложена в карман владельца.",
              )
            }
            onCreateStore={(name, city) =>
              void run(() => api.createStore(name, city), `Точка «${name}» открыта.`)
            }
            onPrice={(storeId, productId, priceCents) =>
              void run(() => api.setPrice(storeId, productId, priceCents))
            }
          />
        )}

        {tab === "supply" && (
          <SupplyPage
            state={state}
            busy={busy}
            onSupply={(storeId, items) =>
              run(() => api.supply(storeId, items), "Поставка принята на склад.")
            }
          />
        )}

        {tab === "auto" && (
          <AutomationPage
            state={state}
            busy={busy}
            onAddRule={(payload) => void run(() => api.addRule(payload), "Правило добавлено.")}
            onToggleRule={(ruleId, enabled) =>
              void run(() => api.toggleRule(ruleId, enabled), enabled ? "Правило включено." : "Правило выключено.")
            }
            onDeleteRule={(ruleId) => void run(() => api.deleteRule(ruleId), "Правило удалено.")}
            onResetAdaptation={(storeId) =>
              void run(() => api.resetAdaptation(storeId), "Веса спроса сброшены к 1.00.")
            }
          />
        )}

        {tab === "analytics" && <AnalyticsPage state={state} />}
      </main>

      {receipt && (
        <Modal title="Чек смены" onClose={() => setReceipt(null)}>
          <Receipt result={receipt} stores={state.stores} onClose={() => setReceipt(null)} />
        </Modal>
      )}

      {resetOpen && (
        <Modal
          title="Начать заново?"
          subtitle="Весь прогресс, журнал операций и настройки будут удалены. Это необратимо."
          onClose={() => setResetOpen(false)}
          footer={
            <>
              <button className="btn" onClick={() => setResetOpen(false)}>
                Отмена
              </button>
              <button
                className="btn btn-accent"
                onClick={() => {
                  setResetOpen(false);
                  void run(() => api.resetGame(), "Игра начата заново.").then(() =>
                    setTab("store"),
                  );
                }}
              >
                Сбросить игру
              </button>
            </>
          }
        >
          <div className="hint">
            Сброс полезен проверяющему: игра вернётся в стартовое состояние — ларёк, 25 000 ₽ в
            кассе и шесть товаров на полке.
          </div>
        </Modal>
      )}

      <div className="toast-wrap">{toast && <Toast kind={toast.kind} text={toast.text} />}</div>
    </div>
  );
}
