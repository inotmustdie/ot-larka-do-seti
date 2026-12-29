import { useState } from "react";
import { TIER_ICON, money, qty } from "../format";
import type { GameState } from "../types";
import { Empty, Modal, Progress } from "../components/ui";

export function AutomationPage({
  state,
  busy,
  onAddRule,
  onToggleRule,
  onDeleteRule,
  onResetAdaptation,
}: {
  state: GameState;
  busy: boolean;
  onAddRule: (payload: {
    store_id: number;
    product_id: number | null;
    threshold: number;
    order_qty: number;
  }) => void;
  onToggleRule: (ruleId: number, enabled: boolean) => void;
  onDeleteRule: (ruleId: number) => void;
  onResetAdaptation: (storeId: number) => void;
}) {
  const [storeId, setStoreId] = useState<number>(state.stores[0]?.id ?? 0);
  const store = state.stores.find((s) => s.id === storeId) ?? state.stores[0];
  const [productId, setProductId] = useState<string>("");
  const [threshold, setThreshold] = useState("10");
  const [orderQty, setOrderQty] = useState("30");
  const [resetOpen, setResetOpen] = useState(false);

  if (!store) return null;

  const rules = state.rules.filter((rule) => rule.store_id === store.id);
  const weights = [...store.stock].sort((a, b) => b.weight - a.weight);
  const changed = weights.filter((item) => Math.abs(item.weight - 1) > 0.004);

  function submit() {
    const thresholdValue = Number(threshold);
    const qtyValue = Number(orderQty);
    if (!Number.isFinite(thresholdValue) || !Number.isFinite(qtyValue)) return;
    onAddRule({
      store_id: store.id,
      product_id: productId ? Number(productId) : null,
      threshold: Math.max(0, Math.round(thresholdValue)),
      order_qty: Math.max(1, Math.round(qtyValue)),
    });
    setProductId("");
  }

  return (
    <div className="stack">
      {state.stores.length > 1 && (
        <div className="seg">
          {state.stores.map((s) => (
            <button
              key={s.id}
              className={s.id === storeId ? "active" : ""}
              onClick={() => setStoreId(s.id)}
            >
              {TIER_ICON[s.tier]} {s.name}
            </button>
          ))}
        </div>
      )}

      <div className="grid-main">
        <div className="stack">
          <section className="card">
            <div className="card-head">
              <div>
                <h3 className="card-title">Правила автозаказа</h3>
                <div className="card-sub">
                  Проверяются в начале каждого дня. Если остаток ниже порога — система заказывает
                  партию и списывает деньги с учётом доставки.
                </div>
              </div>
              <span className="badge badge-muted">{rules.length} правил</span>
            </div>

            <div className="stack" style={{ gap: 8 }}>
              {rules.map((rule) => (
                <div key={rule.id} className={`rule ${rule.enabled ? "" : "off"}`}>
                  <div className="rule-main">
                    <span style={{ fontSize: 20 }}>
                      {rule.product_id ? rule.product_emoji : "🧺"}
                    </span>
                    <div>
                      <div className="rule-title">
                        {rule.product_id ? rule.product_name : "Любой товар с низким остатком"}
                      </div>
                      <div className="rule-meta">
                        остаток ≤ {qty(rule.threshold)} → заказ {qty(rule.order_qty)} шт. ·{" "}
                        {rule.triggers > 0
                          ? `срабатывало ${rule.triggers} раз, последний — день ${rule.last_triggered_day}`
                          : "ещё не срабатывало"}
                      </div>
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <button
                      className={`switch ${rule.enabled ? "on" : ""}`}
                      onClick={() => onToggleRule(rule.id, !rule.enabled)}
                      aria-label={rule.enabled ? "Выключить правило" : "Включить правило"}
                    />
                    <button
                      className="btn btn-icon"
                      onClick={() => onDeleteRule(rule.id)}
                      aria-label="Удалить правило"
                    >
                      🗑
                    </button>
                  </div>
                </div>
              ))}
              {rules.length === 0 && (
                <Empty text="Правил пока нет. Добавьте первое — например, «молоко ≤ 10 → заказ 30 шт.»." />
              )}
            </div>

            <div className="divider" />

            <div className="form-row">
              <label className="field">
                <span className="field-label">Товар</span>
                <select
                  className="select"
                  value={productId}
                  onChange={(event) => setProductId(event.target.value)}
                >
                  <option value="">Любой с низким остатком</option>
                  {store.stock.map((item) => (
                    <option key={item.product_id} value={item.product_id}>
                      {item.emoji} {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field" style={{ maxWidth: 130 }}>
                <span className="field-label">Порог, шт.</span>
                <input
                  className="input mono"
                  inputMode="numeric"
                  value={threshold}
                  onChange={(event) => setThreshold(event.target.value.replace(/\D/g, ""))}
                />
              </label>
              <label className="field" style={{ maxWidth: 150 }}>
                <span className="field-label">Заказ, шт.</span>
                <input
                  className="input mono"
                  inputMode="numeric"
                  value={orderQty}
                  onChange={(event) => setOrderQty(event.target.value.replace(/\D/g, ""))}
                />
              </label>
              <button className="btn btn-primary" disabled={busy} onClick={submit}>
                Добавить правило
              </button>
            </div>
            <div className="hint" style={{ marginTop: 8 }}>
              «Любой товар» выбирает позицию с самым низким остатком на складе. Если не хватает
              денег или места — правило пропускает день, а в журнале появляется событие.
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <div>
                <h3 className="card-title">Журнал адаптации</h3>
                <div className="card-sub">
                  Каждое изменение веса спроса с причиной и исходными данными дня.
                </div>
              </div>
            </div>
            <div className="feed">
              {state.adaptation_log
                .filter((log) => log.store_id === store.id)
                .slice(0, 12)
                .map((log) => (
                  <div className="feed-item" key={log.id}>
                    <div className="feed-day">д.{log.day}</div>
                    <div className="feed-dot gold" />
                    <div>
                      <span style={{ fontWeight: 600 }}>
                        {log.emoji} {log.name}
                      </span>{" "}
                      <span className="num">
                        {log.old_weight.toFixed(2)} → {log.new_weight.toFixed(2)}
                      </span>
                      <div className="small muted">{log.reason}</div>
                      <AdaptDetail raw={log.data_json} />
                    </div>
                  </div>
                ))}
              {state.adaptation_log.filter((log) => log.store_id === store.id).length === 0 && (
                <Empty text="Изменений ещё не было. Закройте пару дней." />
              )}
            </div>
          </section>
        </div>

        <div className="stack">
          <section className="card">
            <div className="card-head">
              <div>
                <h3 className="card-title">Адаптация спроса</h3>
                <div className="card-sub">
                  Вес влияет на спрос следующего дня. {changed.length} из {weights.length} позиций
                  отличаются от базы.
                </div>
              </div>
              <button
                className="btn btn-sm"
                disabled={busy}
                onClick={() => setResetOpen(true)}
              >
                Сбросить
              </button>
            </div>

            <div className="stack" style={{ gap: 0 }}>
              {weights.map((item) => {
                const delta = item.weight - 1;
                return (
                  <div className="weight-row" key={item.product_id} title={item.signal}>
                    <span>{item.emoji}</span>
                    <span className="name">{item.name}</span>
                    <div className="weight-meter">
                      <i style={{ width: `${Math.min(100, (item.weight / 1.8) * 100)}%` }} />
                    </div>
                    <span className="weight-val">{item.weight.toFixed(2)}</span>
                    <span
                      className={`num small ${delta > 0.004 ? "pos" : delta < -0.004 ? "neg" : "muted"}`}
                      style={{ flex: "0 0 46px", textAlign: "right" }}
                    >
                      {delta > 0 ? "+" : ""}
                      {delta.toFixed(2)}
                    </span>
                  </div>
                );
              })}
              {weights.length === 0 && <Empty text="Нет товаров на полках." />}
            </div>

            <div className="divider" />
            <div className="hint">
              Дефицит повышает вес на 4% (максимум 1.80), затоваривание — запас больше четырёх
              дней при слабых продажах — понижает на 4% (минимум 0.50), в остальные дни вес
              плавно возвращается к 1.00. Изменения применяются только к будущим дням.
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <div>
                <h3 className="card-title">Как это работает</h3>
              </div>
            </div>
            <div className="stack" style={{ gap: 10 }}>
              <div className="rec-line">
                <span className="tag">Спрос</span>
                <span className="num small">
                  база × вес × формат × день недели × шум
                </span>
              </div>
              <Progress value={store.demand_mult} max={2.2} tone="gold" />
              <div className="hint">
                В выходные (дни, кратные 7) спрос выше на 25%. Шум ±20% детерминирован сидом, поэтому
                один и тот же день всегда даёт одинаковый результат.
              </div>
              <div className="divider" />
              <div className="rec-line">
                <span className="tag">Доставка</span>
                <span className="num small">
                  {money(30000)} или бесплатно от {money(500000)}
                </span>
              </div>
              <div className="hint">
                Для формата «Сеть» партия дешевле на 5%. Автозаказ использует те же правила
                доставки и скидок, что и ручной.
              </div>
            </div>
          </section>
        </div>
      </div>

      {resetOpen && (
        <Modal          title="Сбросить адаптацию?"
          subtitle="Веса всех товаров вернутся к 1.00. Уже проведённые операции и деньги не изменятся."
          onClose={() => setResetOpen(false)}
          footer={
            <>
              <button className="btn" onClick={() => setResetOpen(false)}>
                Отмена
              </button>
              <button
                className="btn btn-accent"
                onClick={() => {
                  onResetAdaptation(store.id);
                  setResetOpen(false);
                }}
              >
                Сбросить веса
              </button>
            </>
          }
        >
          <div className="hint">
            Это действие попадёт в журнал адаптации отдельной записью «сброс вручную», чтобы можно
            было объяснить, почему веса изменились.
          </div>
        </Modal>
      )}
    </div>
  );
}

function AdaptDetail({ raw }: { raw: string }) {
  const data = parseAdaptData(raw);
  if (!data) return null;
  return (
    <div className="small muted num" style={{ marginTop: 2, opacity: 0.85 }}>
      спрос {data.demand} · продано {data.sold} · упущено {data.lost} · остаток {data.stock_before}
    </div>
  );
}

function parseAdaptData(raw: string): {
  demand: number;
  sold: number;
  lost: number;
  stock_before: number;
} | null {
  try {
    const data = JSON.parse(raw || "{}");
    if (
      typeof data.demand !== "number" ||
      typeof data.sold !== "number" ||
      typeof data.lost !== "number" ||
      typeof data.stock_before !== "number"
    ) {
      return null;
    }
    return data;
  } catch {
    return null;
  }
}
