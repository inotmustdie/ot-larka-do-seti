import { money, qty } from "../format";
import type { AdvanceResult, Store } from "../types";

export function Receipt({
  result,
  stores,
  onClose,
}: {
  result: AdvanceResult;
  stores: Store[];
  onClose: () => void;
}) {
  const days = result.days;
  const revenue = days.reduce((sum, d) => sum + d.revenue_cents, 0);
  const sold = days.reduce((sum, d) => sum + d.stores.reduce((s, x) => s + x.units_sold, 0), 0);
  const lost = days.reduce((sum, d) => sum + d.lost_units, 0);
  const customers = days.reduce((sum, d) => sum + d.stores.reduce((s, x) => s + x.customers, 0), 0);

  const byStore = stores.map((store) => {
    const rows = days.map((d) => d.stores.find((s) => s.store_id === store.id)).filter(Boolean);
    return {
      name: store.name,
      revenue: rows.reduce((sum, r) => sum + (r?.revenue_cents ?? 0), 0),
      sold: rows.reduce((sum, r) => sum + (r?.units_sold ?? 0), 0),
      lost: rows.reduce((sum, r) => sum + (r?.lost_units ?? 0), 0),
    };
  });

  return (
    <div className="receipt">
      <div className="receipt-head">
        <div className="receipt-title">Смена закрыта</div>
        <div className="small muted">
          {days.length === 1 ? `День ${days[0].day}` : `Дни ${days[0].day}–${days[days.length - 1].day}`}
        </div>
      </div>

      {byStore.map((row) => (
        <div key={row.name} style={{ marginTop: 10 }}>
          <div className="receipt-row">
            <span>{row.name}</span>
            <span>{money(row.revenue)}</span>
          </div>
          <div className="receipt-row small muted">
            <span>продано / упущено</span>
            <span>
              {qty(row.sold)} / {qty(row.lost)} шт.
            </span>
          </div>
        </div>
      ))}

      <div className="receipt-row big">
        <span>Выручка</span>
        <span>{money(revenue)}</span>
      </div>
      <div className="receipt-row">
        <span>Покупателей (оценка)</span>
        <span>{qty(customers)}</span>
      </div>
      <div className="receipt-row">
        <span>Продано товаров</span>
        <span>{qty(sold)} шт.</span>
      </div>
      {lost > 0 && (
        <div className="receipt-row" style={{ color: "var(--bad)" }}>
          <span>Упущено из-за пустых полок</span>
          <span>{qty(lost)} шт.</span>
        </div>
      )}
      <div className="receipt-note">
        {lost > 0
          ? "Часть покупателей ушла без покупки. Настройте автозаказ или закупите товар."
          : "Полки выдержали день. Спрос учтён в адаптации."}
        <br />
        Параметры адаптации сохранены — их можно сбросить на вкладке «Автоматизация».
      </div>
      <div style={{ display: "flex", justifyContent: "center", marginTop: 12 }}>
        <button className="btn btn-primary btn-sm" onClick={onClose}>
          Дальше
        </button>
      </div>
    </div>
  );
}
