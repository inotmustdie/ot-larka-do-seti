import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { TIER_ICON, money, qty } from "../format";
import type { Catalog, GameState } from "../types";
import { Empty } from "../components/ui";

export function SupplyPage({
  state,
  busy,
  onSupply,
}: {
  state: GameState;
  busy: boolean;
  onSupply: (
    storeId: number,
    items: { product_id: number; qty: number }[],
  ) => Promise<boolean>;
}) {
  const [storeId, setStoreId] = useState<number>(state.stores[0]?.id ?? 0);
  const store = state.stores.find((s) => s.id === storeId) ?? state.stores[0];
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("Все");
  const [hideLocked, setHideLocked] = useState(true);
  const [cart, setCart] = useState<Record<number, number>>({});

  async function load() {
    if (!store) return;
    setLoading(true);
    try {
      setCatalog(await api.catalog(store.id));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setCart({});
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storeId]);

  const items = catalog?.items ?? [];
  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return items.filter((item) => {
      if (hideLocked && !item.available) return false;
      if (category !== "Все" && item.category !== category) return false;
      if (needle && !item.name.toLowerCase().includes(needle)) return false;
      return true;
    });
  }, [items, search, category, hideLocked]);

  const subtotal = Object.entries(cart).reduce((sum, [id, count]) => {
    const item = items.find((i) => i.id === Number(id));
    return sum + (item ? item.cost_cents * count : 0);
  }, 0);
  const discount = store?.tier === "chain" ? Math.round(subtotal * 0.05) : 0;
  const delivery =
    subtotal === 0
      ? 0
      : subtotal - discount >= (catalog?.free_delivery_from_cents ?? 500000)
        ? 0
        : (catalog?.delivery_fee_cents ?? 30000);
  const total = subtotal - discount + delivery;
  const cartQty = Object.values(cart).reduce((sum, n) => sum + n, 0);
  const freeSpace = (store?.capacity ?? 0) - (store?.used_capacity ?? 0);
  const overCapacity = cartQty > freeSpace;
  const overCash = total > (store?.cash_cents ?? 0);
  const canSubmit = cartQty > 0 && !overCapacity && !overCash && !busy;
  const toFreeDelivery = (catalog?.free_delivery_from_cents ?? 500000) - (subtotal - discount);

  function setQty(productId: number, value: number) {
    setCart((prev) => {
      const next = { ...prev };
      if (value <= 0) delete next[productId];
      else next[productId] = Math.min(5000, value);
      return next;
    });
  }

  async function submit() {
    if (!store) return;
    const payload = Object.entries(cart).map(([id, count]) => ({
      product_id: Number(id),
      qty: count,
    }));
    const ok = await onSupply(store.id, payload);
    if (ok) {
      setCart({});
      await load();
    }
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

      <section className="card">
        <div className="card-head">
          <div>
            <h3 className="card-title">Закупка</h3>
            <div className="card-sub">
              Заказ приходит сразу. Бесплатная доставка от{" "}
              {money(catalog?.free_delivery_from_cents ?? 500000)}, иначе{" "}
              {money(catalog?.delivery_fee_cents ?? 30000)}.{" "}
              {store?.tier === "chain" && "Для сети действует скидка 5% на партию."}
            </div>
          </div>
          <div style={{ textAlign: "right" }}>
            <div className="tag">В кассе</div>
            <div className="num" style={{ fontSize: 20, fontWeight: 800 }}>
              {money(store?.cash_cents ?? 0)}
            </div>
          </div>
        </div>

        <div className="toolbar">
          <input
            className="input search"
            placeholder="Найти товар: молоко, хлеб…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <label className="chip" style={{ userSelect: "none" }}>
            <input
              type="checkbox"
              checked={hideLocked}
              onChange={(event) => setHideLocked(event.target.checked)}
              style={{ marginRight: 6, verticalAlign: "-1px" }}
            />
            только доступные
          </label>
        </div>
        <div className="chips" style={{ marginTop: 10 }}>
          {["Все", ...(catalog?.categories ?? [])].map((name) => (
            <button
              key={name}
              className={`chip ${category === name ? "active" : ""}`}
              onClick={() => setCategory(name)}
            >
              {name}
            </button>
          ))}
        </div>
      </section>

      {loading ? (
        <div className="card empty">Загружаем каталог…</div>
      ) : filtered.length === 0 ? (
        <div className="card">
          <Empty text="Ничего не нашлось. Измените фильтры." />
        </div>
      ) : (
        <div className="catalog-grid">
          {filtered.map((item) => {
            const count = cart[item.id] ?? 0;
            return (
              <div
                key={item.id}
                className={`catalog-item ${item.available ? "" : "locked"} ${
                  count > 0 ? "in-cart" : ""
                }`}
              >
                <div className="catalog-head">
                  <span className="catalog-emoji">{item.emoji}</span>
                  <div style={{ minWidth: 0 }}>
                    <div className="catalog-name">{item.name}</div>
                    <div className="catalog-meta">
                      {item.category} · на полке {qty(item.qty)} шт.
                    </div>
                  </div>
                </div>

                <div className="catalog-meta">
                  Закупка {money(item.cost_cents)} · продажа {money(item.price_cents)} · спрос{" "}
                  {item.base_demand}/день
                </div>

                {item.available ? (
                  <>
                    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                      <div className="stepper" style={{ flex: "1 1 auto" }}>
                        <button onClick={() => setQty(item.id, count - 5)} aria-label="Минус 5">
                          −
                        </button>
                        <input
                          inputMode="numeric"
                          value={count === 0 ? "" : count}
                          placeholder="0"
                          onChange={(event) =>
                            setQty(item.id, Math.max(0, Number(event.target.value.replace(/\D/g, "")) || 0))
                          }
                        />
                        <button onClick={() => setQty(item.id, count + 5)} aria-label="Плюс 5">
                          +
                        </button>
                      </div>
                      <button
                        className="btn btn-sm"
                        title="Закупить примерно на 3 дня продаж"
                        onClick={() =>
                          setQty(
                            item.id,
                            Math.max(0, Math.round(item.base_demand * 3) - item.qty),
                          )
                        }
                      >
                        норма
                      </button>
                    </div>
                    {count > 0 && (
                      <div className="small muted">
                        {qty(count)} шт. · {money(item.cost_cents * count)}
                      </div>
                    )}
                  </>
                ) : (
                  <span className="badge badge-muted">
                    с этапа «{item.min_tier === "shop" ? "Магазин" : "Сеть"}»
                  </span>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="cart">
        <div className="cart-line">
          <span className="label">Позиций</span>
          <span className="value num">{Object.keys(cart).length}</span>
        </div>
        <div className="cart-line">
          <span className="label">Товар</span>
          <span className="value num">{money(subtotal)}</span>
        </div>
        {discount > 0 && (
          <div className="cart-line">
            <span className="label">Скидка сети</span>
            <span className="value num">−{money(discount)}</span>
          </div>
        )}
        <div className="cart-line">
          <span className="label">Доставка</span>
          <span className="value num">{delivery === 0 ? "бесплатно" : money(delivery)}</span>
        </div>
        <div className="cart-line">
          <span className="label">Итого</span>
          <span className="value num">{money(total)}</span>
        </div>
        <div style={{ flex: "1 1 auto" }} />
        <div className="cart-line">
          <span className="label">Свободно на складе</span>
          <span className={`value num ${overCapacity ? "cart-warn" : ""}`}>
            {qty(Math.max(0, freeSpace - cartQty))} шт.
          </span>
        </div>
        {(overCapacity || overCash) && (
          <div className="cart-warn">
            {overCapacity && "Заказ больше свободного места. "}
            {overCash && `Не хватает ${money(total - (store?.cash_cents ?? 0))}.`}
          </div>
        )}
        {!overCash && total > 0 && toFreeDelivery > 0 && (
          <div className="cart-warn">До бесплатной доставки: {money(toFreeDelivery)}</div>
        )}
        <button className="btn btn-primary" disabled={!canSubmit} onClick={submit}>
          {busy ? <span className="spinner" /> : `Заказать · ${money(total)}`}
        </button>
      </div>
    </div>
  );
}
