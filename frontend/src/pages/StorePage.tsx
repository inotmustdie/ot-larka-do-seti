import { useState } from "react";
import { TIER_ICON, money, qty } from "../format";
import type { GameState, StockItem, Store } from "../types";
import { Modal, Progress } from "../components/ui";

const CITY_OPTIONS = ["Брянск", "Орёл", "Тула", "Калуга", "Смоленск"];

export function StorePage({
  state,
  busy,
  onAdvance,
  onUpgrade,
  onWithdraw,
  onCreateStore,
  onPrice,
}: {
  state: GameState;
  busy: boolean;
  onAdvance: (days: number) => void;
  onUpgrade: (storeId: number) => void;
  onWithdraw: (storeId: number, amountCents: number) => void;
  onCreateStore: (name: string, city: string) => void;
  onPrice: (storeId: number, productId: number, priceCents: number) => void;
}) {
  const [selectedId, setSelectedId] = useState<number>(state.stores[0]?.id ?? 0);
  const store = state.stores.find((s) => s.id === selectedId) ?? state.stores[0];
  const [withdrawValue, setWithdrawValue] = useState("");
  const [priceEdit, setPriceEdit] = useState<{ id: number; value: string } | null>(null);
  const [newStoreOpen, setNewStoreOpen] = useState(false);
  const [newStoreName, setNewStoreName] = useState("");
  const [newStoreCity, setNewStoreCity] = useState(CITY_OPTIONS[0]);

  if (!store) return null;

  const usedPct = Math.round((store.used_capacity / store.capacity) * 100);
  const capacityTone = usedPct > 92 ? "warn" : usedPct > 75 ? "gold" : "green";
  const upgrade = store.upgrade;

  const withdrawCents = Math.round(Number(withdrawValue.replace(",", ".")) * 100) || 0;

  function submitPrice(item: StockItem) {
    if (!priceEdit) return;
    const cents = Math.round(Number(priceEdit.value.replace(",", ".")) * 100);
    if (cents > 0 && cents !== item.price_cents) {
      onPrice(store.id, item.product_id, cents);
    }
    setPriceEdit(null);
  }

  return (
    <div className="stack">
      {state.stores.length > 1 && (
        <div className="seg">
          {state.stores.map((s) => (
            <button
              key={s.id}
              className={s.id === store.id ? "active" : ""}
              onClick={() => setSelectedId(s.id)}
            >
              {TIER_ICON[s.tier]} {s.name}
            </button>
          ))}
        </div>
      )}

      <div className="grid-main">
        <div className="stack">
          <section className="card hero rise">
            <span className="hero-emoji">{TIER_ICON[store.tier]}</span>
            <div className="hero-top">
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <h2 className="hero-title">{store.name}</h2>
                  <span className="badge badge-tier">
                    {TIER_ICON[store.tier]} {store.tier_label}
                  </span>
                </div>
                <div className="hero-meta">
                  {store.city} · открыт в день {store.opened_day} · открытых точек: {state.stores.length}
                </div>
              </div>
              <div className="hero-money">
                <div className="label">В кассе</div>
                <div className="value num">{money(store.cash_cents)}</div>
                <div className="small muted">
                  сегодня: {money(store.today?.revenue_cents ?? 0)}
                </div>
              </div>
            </div>

            <div className="hero-rows">
              <div className="mini-stat">
                <div className="label">Аренда</div>
                <div className="value num">{money(store.rent_cents)}</div>
                <div className="small muted">за игровой день</div>
              </div>
              <div className="mini-stat">
                <div className="label">Склад</div>
                <div className="value num">
                  {qty(store.used_capacity)} / {qty(store.capacity)}
                </div>
                <div style={{ marginTop: 5 }}>
                  <Progress value={store.used_capacity} max={store.capacity} tone={capacityTone} />
                </div>
              </div>
              <div className="mini-stat">
                <div className="label">Спрос</div>
                <div className="value num">×{store.demand_mult.toFixed(2)}</div>
                <div className="small muted">множитель формата</div>
              </div>
              <div className="mini-stat">
                <div className="label">Упущено сегодня</div>
                <div className={`value num ${(store.today?.lost_units ?? 0) > 0 ? "neg" : ""}`}>
                  {qty(store.today?.lost_units ?? 0)} шт.
                </div>
                <div className="small muted">ушли без покупки</div>
              </div>
            </div>

            {upgrade && (
              <div
                style={{
                  marginTop: 14,
                  padding: 12,
                  borderRadius: 12,
                  border: "1px dashed var(--line)",
                  background: "#fbf5e7",
                  display: "flex",
                  gap: 12,
                  alignItems: "center",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <div className="tag">Развитие</div>
                  <div style={{ fontWeight: 700 }}>
                    Расширить до «{upgrade.to_label}»
                  </div>
                  <div className="hint">
                    Склад {qty(upgrade.new_capacity)} шт. · аренда {money(upgrade.new_rent_cents)}/день ·
                    спрос ×{upgrade.new_demand_mult.toFixed(2)} · +{upgrade.unlock_products} товаров
                  </div>
                </div>
                <button
                  className="btn btn-accent"
                  disabled={busy || !upgrade.can_afford}
                  onClick={() => onUpgrade(store.id)}
                >
                  Расширить за {money(upgrade.cost_cents)}
                </button>
              </div>
            )}
            {upgrade && !upgrade.can_afford && (
              <div className="hint" style={{ marginTop: 6 }}>
                Не хватает {money(upgrade.cost_cents - store.cash_cents)}: расширение спишет деньги
                из кассы, поэтому лучше накопить с запасом на закупку.
              </div>
            )}

            {!upgrade && state.can_open_store && (
              <div
                style={{
                  marginTop: 14,
                  padding: 12,
                  borderRadius: 12,
                  border: "1px dashed var(--line)",
                  background: "#fbf5e7",
                  display: "flex",
                  gap: 12,
                  alignItems: "center",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <div className="tag">Развитие</div>
                  <div style={{ fontWeight: 700 }}>Открыть новую точку</div>
                  <div className="hint">
                    {money(state.new_store_cost_cents)}: из них 50 000 ₽ — оборотный капитал новой точки.
                  </div>
                </div>
                <button className="btn btn-accent" onClick={() => setNewStoreOpen(true)}>
                  Открыть точку
                </button>
              </div>
            )}

            <div className="divider" />

            <div
              style={{
                display: "flex",
                gap: 10,
                alignItems: "flex-end",
                flexWrap: "wrap",
                justifyContent: "space-between",
              }}
            >
              <div style={{ flex: "1 1 220px" }}>
                <div className="tag">Прибыль владельца</div>
                <div className="small muted">
                  Забрать часть кассы себе. В кармане: <b className="num">{money(state.pocket_cents)}</b>
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <input
                  className="input mono"
                  style={{ width: 130 }}
                  inputMode="decimal"
                  placeholder="Сумма, ₽"
                  value={withdrawValue}
                  onChange={(event) => setWithdrawValue(event.target.value)}
                />
                <button
                  className="btn"
                  disabled={busy || withdrawCents <= 0 || withdrawCents > store.cash_cents}
                  onClick={() => {
                    onWithdraw(store.id, withdrawCents);
                    setWithdrawValue("");
                  }}
                >
                  Забрать
                </button>
              </div>
            </div>
          </section>

          <div className="mobile-day-actions">
            <button className="btn btn-primary" disabled={busy} onClick={() => onAdvance(1)}>
              {busy ? <span className="spinner" /> : "Закрыть день →"}
            </button>
            <button className="btn" disabled={busy} onClick={() => onAdvance(7)}>
              +7 дней
            </button>
          </div>

          <section className="card rise">
            <div className="card-head">
              <div>
                <h3 className="card-title">Полки</h3>
                <div className="card-sub">
                  Нажмите на цену, чтобы изменить её. Повышение цены снижает спрос, понижение —
                  повышает.
                </div>
              </div>
              <span className="badge badge-muted">{store.stock.length} позиций</span>
            </div>

            {store.stock.length === 0 ? (
              <div className="empty">Полки пусты. Загляните на вкладку «Закупка».</div>
            ) : (
              <div className="shelf">
                {[...store.stock]
                  .sort((a, b) => b.qty - a.qty)
                  .map((item) => (
                    <div
                      key={item.product_id}
                      className={`shelf-item ${item.qty === 0 ? "empty" : item.low ? "low" : ""}`}
                    >
                      <div className="shelf-top">
                        <span className="shelf-emoji">{item.emoji}</span>
                        <span className="weight" title={`Адаптация спроса: ${item.weight.toFixed(2)}`}>
                          ×{item.weight.toFixed(2)}
                        </span>
                      </div>
                      <div className="shelf-name">{item.name}</div>
                      <div className="weight">
                        <div className="weight-bar">
                          <span style={{ width: `${Math.min(100, (item.weight / 1.8) * 100)}%` }} />
                        </div>
                      </div>
                      <div className="shelf-bottom">
                        <div className={`shelf-qty num ${item.qty === 0 ? "zero" : ""}`}>
                          {qty(item.qty)}
                          <small>шт.</small>
                        </div>
                        {priceEdit?.id === item.product_id ? (
                          <input
                            className="price-edit"
                            autoFocus
                            inputMode="decimal"
                            value={priceEdit.value}
                            onChange={(event) =>
                              setPriceEdit({ id: item.product_id, value: event.target.value })
                            }
                            onBlur={() => submitPrice(item)}
                            onKeyDown={(event) => {
                              if (event.key === "Enter") submitPrice(item);
                              if (event.key === "Escape") setPriceEdit(null);
                            }}
                          />
                        ) : (
                          <button
                            className="shelf-price num"
                            title="Изменить цену"
                            onClick={() =>
                              setPriceEdit({
                                id: item.product_id,
                                value: (item.price_cents / 100).toFixed(0),
                              })
                            }
                          >
                            {money(item.price_cents)}
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </section>
        </div>

        <div className="stack">
          <section className="card day-panel rise">
            <div className="tag" style={{ color: "rgba(247,240,224,.55)" }}>
              Смена
            </div>
            <div className="day-big num">
              {state.day}
              <span>день</span>
            </div>
            <div className="card-sub">
              Закрытие дня запускает продажи, аренду и проверку правил автозаказа.
            </div>
            <div className="btn-row" style={{ marginTop: 14 }}>
              <button
                className="btn btn-primary"
                disabled={busy}
                onClick={() => onAdvance(1)}
                style={{ flex: "1 1 100%" }}
              >
                {busy ? <span className="spinner" /> : "Закрыть день →"}
              </button>
              <button className="btn" disabled={busy} onClick={() => onAdvance(7)}>
                +7 дней
              </button>
              <button className="btn" disabled={busy} onClick={() => onAdvance(30)}>
                +30 дней
              </button>
            </div>
            <div className="small" style={{ marginTop: 12, color: "rgba(247,240,224,.6)" }}>
              {store.today
                ? `Последний день: ${money(store.today.revenue_cents)}, продано ${qty(
                    store.today.units_sold,
                  )} шт.`
                : "Первый день ещё не закрыт."}
            </div>

            <div className="divider" style={{ background: "rgba(247,240,224,.14)" }} />
            <div className="tag" style={{ color: "rgba(247,240,224,.55)" }}>
              Покупатели сегодня
            </div>
            <div className="customers">
              {customerBubbles(store, state.day).map((bubble, index) => (
                <span className="customer" key={index}>
                  <span>{bubble.emoji}</span>
                  {bubble.text}
                </span>
              ))}
            </div>
          </section>

          <section className="card rise">
            <div className="card-head">
              <div>
                <h3 className="card-title">Что происходит</h3>
                <div className="card-sub">Журнал событий: поставки, автозаказ, расширение.</div>
              </div>
            </div>
            <div className="feed">
              {state.events.slice(0, 10).map((event) => (
                <div className="feed-item" key={event.id}>
                  <div className="feed-day">д.{event.day}</div>
                  <div
                    className={`feed-dot ${
                      event.kind === "auto_blocked"
                        ? "warn"
                        : ["upgrade", "store", "supply", "reset"].includes(event.kind)
                          ? "gold"
                          : ""
                    }`}
                  />
                  <div>{event.message}</div>
                </div>
              ))}
              {state.events.length === 0 && <div className="empty">Пока тихо.</div>}
            </div>
          </section>

          <section className="card rise">
            <div className="card-head">
              <div>
                <h3 className="card-title">Как играть</h3>
              </div>
            </div>
            <ol className="hint" style={{ paddingLeft: 18, margin: 0, lineHeight: 1.7 }}>
              <li>Закупите товар — иначе полки опустеют.</li>
              <li>Настройте автозаказ, чтобы не закупать вручную каждый день.</li>
              <li>Закрывайте дни и копите на расширение.</li>
              <li>Следите за адаптацией спроса: система меняет веса по продажам.</li>
            </ol>
          </section>
        </div>
      </div>

      {newStoreOpen && (
        <Modal
          title="Новая точка"
          subtitle={`Открытие стоит ${money(state.new_store_cost_cents)}. Половина суммы станет оборотным капиталом точки.`}
          onClose={() => setNewStoreOpen(false)}
          footer={
            <>
              <button className="btn" onClick={() => setNewStoreOpen(false)}>
                Отмена
              </button>
              <button
                className="btn btn-primary"
                disabled={busy || newStoreName.trim().length < 2}
                onClick={() => {
                  onCreateStore(newStoreName.trim(), newStoreCity);
                  setNewStoreOpen(false);
                  setNewStoreName("");
                }}
              >
                Открыть
              </button>
            </>
          }
        >
          <div className="stack">
            <label className="field">
              <span className="field-label">Название</span>
              <input
                className="input"
                autoFocus
                placeholder="Например, «У дома»"
                value={newStoreName}
                onChange={(event) => setNewStoreName(event.target.value)}
              />
            </label>
            <label className="field">
              <span className="field-label">Город</span>
              <select
                className="select"
                value={newStoreCity}
                onChange={(event) => setNewStoreCity(event.target.value)}
              >
                {CITY_OPTIONS.map((city) => (
                  <option key={city} value={city}>
                    {city}
                  </option>
                ))}
              </select>
            </label>
            <div className="hint">
              Новая точка открывается форматом «Магазин»: склад 900 шт., спрос ×1,55. Первый завоз
              уже включён.
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

function customerBubbles(store: Store, day: number) {
  const top = [...store.stock].sort((a, b) => b.weight - a.weight).slice(0, 4);
  if (top.length === 0) return [{ emoji: "🙂", text: "А когда откроетесь?" }];
  const templates = [
    (name: string) => `Есть «${name}»?`,
    (name: string) => `Сколько стоит «${name}»?`,
    (name: string) => `Когда завоз «${name}»?`,
    (name: string) => `Дайте два: «${name}»`,
  ];
  return top.map((item, index) => ({
    emoji: item.emoji,
    text: templates[(day + index) % templates.length](item.name),
  }));
}
