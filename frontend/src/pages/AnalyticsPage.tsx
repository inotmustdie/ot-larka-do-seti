import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { OP_LABEL, TIER_ICON, money, qty } from "../format";
import type {
  DayStat,
  GameState,
  Operation,
  OperationsPage,
  Reconcile,
  Summary,
} from "../types";
import { Empty } from "../components/ui";

export function AnalyticsPage({ state }: { state: GameState }) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [reconcile, setReconcile] = useState<Reconcile | null>(null);
  const [ops, setOps] = useState<OperationsPage | null>(null);
  const [loading, setLoading] = useState(true);

  const [storeFilter, setStoreFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [search, setSearch] = useState("");
  const [dayFrom, setDayFrom] = useState("");
  const [dayTo, setDayTo] = useState("");
  const [page, setPage] = useState(1);
  const [expanded, setExpanded] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    const storeId = storeFilter ? Number(storeFilter) : undefined;
    Promise.all([api.summary(storeId), api.reconcile(storeId)])
      .then(([nextSummary, nextReconcile]) => {
        if (!alive) return;
        setSummary(nextSummary);
        setReconcile(nextReconcile);
      })
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [state.day, state.cash_total_cents, storeFilter]);

  useEffect(() => {
    let alive = true;
    api
      .operations({
        store_id: storeFilter || undefined,
        types: typeFilter || undefined,
        q: search.trim() || undefined,
        day_from: dayFrom || undefined,
        day_to: dayTo || undefined,
        page,
        limit: 20,
      })
      .then((result) => alive && setOps(result));
    return () => {
      alive = false;
    };
  }, [state.day, storeFilter, typeFilter, search, dayFrom, dayTo, page, state.cash_total_cents]);

  useEffect(() => {
    setPage(1);
  }, [storeFilter, typeFilter, search, dayFrom, dayTo]);

  const totals = summary?.totals;
  const maxTopRevenue = useMemo(
    () => Math.max(1, ...(summary?.top_products.map((p) => p.revenue_cents) ?? [1])),
    [summary],
  );

  return (
    <div className="stack">
      <div className="toolbar">
        <div className="seg">
          <button className={storeFilter === "" ? "active" : ""} onClick={() => setStoreFilter("")}>
            Вся сеть
          </button>
          {state.stores.map((store) => (
            <button
              key={store.id}
              className={storeFilter === String(store.id) ? "active" : ""}
              onClick={() => setStoreFilter(String(store.id))}
            >
              {TIER_ICON[store.tier]} {store.name}
            </button>
          ))}
        </div>
        <div style={{ flex: "1 1 auto" }} />
        <span className={`badge ${reconcile?.ok ? "badge-ok" : "badge-bad"}`}>
          {reconcile?.ok ? "✓ Сверка сходится" : "⚠ Есть расхождение"}
        </span>
      </div>

      {loading && !summary ? (
        <div className="card empty">Считаем итоги…</div>
      ) : (
        <>
          <section className="card">
            <div className="card-head">
              <div>
                <h3 className="card-title">Итоги</h3>
                <div className="card-sub">
                  Операционный результат = выручка − себестоимость проданного − аренда. Капитальные
                  расходы и изъятия показаны отдельно.
                </div>
              </div>
            </div>
            <div className="kpi-grid">
              <div className="kpi">
                <div className="label">Выручка</div>
                <div className="value num">{money(totals?.revenue_cents ?? 0)}</div>
                <div className="hint">за {totals?.days_played ?? 0} дней</div>
              </div>
              <div className="kpi">
                <div className="label">Валовая прибыль</div>
                <div className="value num">{money(totals?.gross_cents ?? 0)}</div>
                <div className="hint">
                  минус себестоимость {money(totals?.cogs_cents ?? 0)}
                </div>
              </div>
              <div className="kpi">
                <div className="label">Операционный результат</div>
                <div
                  className={`value num ${(totals?.operating_result_cents ?? 0) >= 0 ? "" : "neg"}`}
                >
                  {money(totals?.operating_result_cents ?? 0)}
                </div>
                <div className="hint">аренда {money(totals?.rent_cents ?? 0)}</div>
              </div>
              <div className="kpi">
                <div className="label">Закуплено товара</div>
                <div className="value num">{money(totals?.supplies_cents ?? 0)}</div>
                <div className="hint">включая автозаказ</div>
              </div>
              <div className="kpi">
                <div className="label">Забрано владельцем</div>
                <div className="value num">{money(totals?.pocket_cents ?? 0)}</div>
                <div className="hint">хранится отдельно от кассы</div>
              </div>
              <div className="kpi">
                <div className="label">Упущено продаж</div>
                <div className={`value num ${(totals?.lost_units ?? 0) > 0 ? "neg" : ""}`}>
                  {qty(totals?.lost_units ?? 0)} шт.
                </div>
                <div className="hint">спрос без товара на полке</div>
              </div>
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <div>
                <h3 className="card-title">Выручка по дням</h3>
                <div className="card-sub">
                  Нижняя часть столбца — себестоимость, верхняя — валовая прибыль.
                </div>
              </div>
              <div className="chart-legend">
                <span>
                  <i className="legend-dot" style={{ background: "#2b6a4f" }} />
                  прибыль
                </span>
                <span>
                  <i className="legend-dot" style={{ background: "#d9a441" }} />
                  себестоимость
                </span>
              </div>
            </div>
            <RevenueChart data={summary?.series ?? []} />          </section>

          <div className="grid-main">
            <section className="card">
              <div className="card-head">
                <div>
                  <h3 className="card-title">Сверка с журналом</h3>
                  <div className="card-sub">
                    Деньги и остатки пересчитаны из операций и сравнены с текущими значениями.
                  </div>
                </div>
              </div>
              {!reconcile ? (
                <Empty text="Нет данных." />
              ) : (
                <div className="stack" style={{ gap: 14 }}>
                  {reconcile.stores.map((store) => (
                    <div key={store.store_id} className="reconcile">
                      <div className={`rec-head ${store.ok ? "" : "bad"}`}>
                        <span>{store.ok ? "✓" : "⚠"}</span>
                        <span style={{ flex: 1 }}>{store.store_name}</span>
                        <span className="num small">
                          {store.ok ? "расхождений нет" : `расхождение ${money(store.cash_diff_cents)}`}
                        </span>
                      </div>
                      <div className="rec-eq">
                        <div className="rec-line">
                          <span>Начальный капитал</span>
                          <span className="num">{money(store.initial_cents)}</span>
                        </div>
                        {store.flows
                          .filter((flow) => flow.amount_cents !== 0 && flow.type !== "opening")
                          .map((flow) => (
                            <div className="rec-line" key={flow.type}>
                              <span className="muted">
                                {flow.amount_cents >= 0 ? "+" : "−"} {flow.label}
                              </span>
                              <span className={`num ${flow.amount_cents >= 0 ? "pos" : "neg"}`}>
                                {money(Math.abs(flow.amount_cents))}
                              </span>
                            </div>
                          ))}
                        <div className="rec-line total">
                          <span>Расчётный остаток</span>
                          <span className="num">{money(store.computed_cash_cents)}</span>
                        </div>
                        <div className="rec-line">
                          <span className="muted">В кассе по факту</span>
                          <span className="num">{money(store.stored_cash_cents)}</span>
                        </div>
                      </div>
                      {store.stock_mismatches.length > 0 && (
                        <div className="rec-stock">
                          Расхождения по складу:
                          {store.stock_mismatches.map((row) => (
                            <div key={row.product_id}>
                              {row.name}: в журнале {row.ledger_qty}, на полке {row.stock_qty}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                  <div className="hint">
                    Проверка идёт по каждой операции: продажа уменьшает склад и увеличивает кассу,
                    закупка — наоборот. Изъятия и капитальные расходы уменьшают кассу, но не склад.
                  </div>
                </div>
              )}
            </section>

            <div className="stack">
              <section className="card">
                <div className="card-head">
                  <div>
                    <h3 className="card-title">Топ товаров</h3>
                    <div className="card-sub">По выручке за всё время.</div>
                  </div>
                </div>
                <div className="stack" style={{ gap: 8 }}>
                  {(summary?.top_products ?? []).map((product) => (
                    <div key={product.name}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          gap: 8,
                          fontSize: 13,
                        }}
                      >
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
                          {product.emoji} {product.name}
                        </span>
                        <span className="num" style={{ fontWeight: 650 }}>
                          {money(product.revenue_cents)}
                        </span>
                      </div>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <div className="bar" style={{ flex: 1 }}>
                          <div
                            className="bar-fill gold"
                            style={{ width: `${(product.revenue_cents / maxTopRevenue) * 100}%` }}
                          />
                        </div>
                        <span className="small muted num">{qty(product.qty)} шт.</span>
                      </div>
                    </div>
                  ))}
                  {(summary?.top_products ?? []).length === 0 && <Empty text="Продаж ещё не было." />}
                </div>
              </section>

              <section className="card">
                <div className="card-head">
                  <div>
                    <h3 className="card-title">Замороженный товар</h3>
                    <div className="card-sub">Лежит 7+ дней без продаж.</div>
                  </div>
                </div>
                <div className="stack" style={{ gap: 6 }}>
                  {(summary?.dead_stock ?? []).map((row) => (
                    <div
                      key={`${row.store_id}-${row.name}`}
                      style={{ display: "flex", justifyContent: "space-between", gap: 8, fontSize: 13 }}
                    >
                      <span>
                        {row.emoji} {row.name}
                      </span>
                      <span className="num muted">
                        {qty(row.qty)} шт. · {money(row.qty * row.price_cents)}
                      </span>
                    </div>
                  ))}
                  {(summary?.dead_stock ?? []).length === 0 && (
                    <Empty text="Всё продаётся — заморозки нет." />
                  )}
                </div>
              </section>
            </div>
          </div>

          <section className="card">
            <div className="card-head">
              <div>
                <h3 className="card-title">Журнал операций</h3>
                <div className="card-sub">
                  Каждая строка — изменение денег и остатков. Нажмите на строку, чтобы увидеть
                  состав.
                </div>
              </div>
              <span className="badge badge-muted">{ops?.total ?? 0} записей</span>
            </div>

            <div className="toolbar">
              <input
                className="input search"
                placeholder="Поиск по описанию и товару"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
              <select
                className="select"
                style={{ maxWidth: 170 }}
                value={typeFilter}
                onChange={(event) => setTypeFilter(event.target.value)}
              >
                <option value="">Все операции</option>
                <option value="sale">Продажи</option>
                <option value="supply">Закупки</option>
                <option value="auto_supply">Автозакупки</option>
                <option value="rent">Аренда</option>
                <option value="withdraw">Изъятия</option>
                <option value="capex">Расширение</option>
                <option value="transfer_in,transfer_out">Переводы</option>
              </select>
              <input
                className="input mono"
                style={{ maxWidth: 100 }}
                placeholder="день с"
                value={dayFrom}
                onChange={(event) => setDayFrom(event.target.value.replace(/\D/g, ""))}
              />
              <input
                className="input mono"
                style={{ maxWidth: 100 }}
                placeholder="день по"
                value={dayTo}
                onChange={(event) => setDayTo(event.target.value.replace(/\D/g, ""))}
              />
              <div style={{ flex: "1 1 auto" }} />
              <span className="small muted">
                Чистое движение денег:{" "}
                <b className={`num ${(ops?.net_cents ?? 0) >= 0 ? "pos" : "neg"}`}>
                  {money(ops?.net_cents ?? 0)}
                </b>
              </span>
            </div>

            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="ops-table">
                <thead>
                  <tr>
                    <th style={{ width: 60 }}>День</th>
                    <th style={{ width: 130 }}>Тип</th>
                    <th style={{ width: 150 }}>Магазин</th>
                    <th>Описание</th>
                    <th style={{ width: 130, textAlign: "right" }}>Сумма</th>
                  </tr>
                </thead>
                <tbody>
                  {(ops?.items ?? []).map((operation) => (
                    <OperationRow
                      key={operation.id}
                      operation={operation}
                      expanded={expanded === operation.id}
                      onToggle={() => setExpanded(expanded === operation.id ? null : operation.id)}
                    />
                  ))}
                </tbody>
              </table>
              {ops && ops.items.length === 0 && <Empty text="Под фильтр ничего не попало." />}
            </div>

            <div className="pager">
              <span>
                Стр. {ops?.page ?? 1} из {ops?.pages ?? 1}
              </span>
              <button
                className="btn btn-sm"
                disabled={(ops?.page ?? 1) <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                ←
              </button>
              <button
                className="btn btn-sm"
                disabled={(ops?.page ?? 1) >= (ops?.pages ?? 1)}
                onClick={() => setPage((p) => p + 1)}
              >
                →
              </button>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

function OperationRow({
  operation,
  expanded,
  onToggle,
}: {
  operation: Operation;
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <>
      <tr className="clickable" onClick={onToggle}>
        <td className="num">{operation.day}</td>
        <td>
          <span className={`type-pill ${operation.type}`}>
            {OP_LABEL[operation.type] ?? operation.type}
          </span>
        </td>
        <td>{operation.store_name}</td>
        <td>
          {operation.note}
          {operation.items.length > 0 && (
            <span className="muted small"> · {operation.items.length} поз.</span>
          )}
        </td>
        <td
          className={`num ${operation.amount_cents >= 0 ? "pos" : "neg"}`}
          style={{ textAlign: "right", whiteSpace: "nowrap" }}
        >
          {money(operation.amount_cents, { sign: true })}
        </td>
      </tr>
      {expanded && operation.items.length > 0 && (
        <tr className="detail-row">
          <td colSpan={5}>
            <table style={{ minWidth: 0 }}>
              <thead>
                <tr>
                  <th>Товар</th>
                  <th>Кол-во</th>
                  <th>Цена</th>
                  <th style={{ textAlign: "right" }}>Сумма</th>
                </tr>
              </thead>
              <tbody>
                {operation.items.map((item) => (
                  <tr key={item.product_id}>
                    <td>
                      {item.emoji} {item.name}
                    </td>
                    <td className="num">{qty(item.qty)}</td>
                    <td className="num">{money(item.unit_cents)}</td>
                    <td className="num" style={{ textAlign: "right" }}>
                      {money(item.amount_cents)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </td>
        </tr>
      )}
    </>
  );
}

function RevenueChart({ data }: { data: DayStat[] }) {
  if (data.length === 0) return <Empty text="Закройте первый день, чтобы увидеть график." />;

  const width = 760;
  const height = 200;
  const pad = { left: 58, right: 10, top: 10, bottom: 26 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const max = Math.max(...data.map((d) => d.revenue_cents), 1);
  const step = innerW / data.length;
  const barWidth = Math.max(4, Math.min(26, step * 0.62));
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  return (
    <div>
      <div className="chart-scroll">
        <svg
        className="chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Выручка по дням"
      >
        {ticks.map((tick) => {
          const y = pad.top + innerH - innerH * tick;
          return (
            <g key={tick}>
              <line
                x1={pad.left}
                x2={width - pad.right}
                y1={y}
                y2={y}
                stroke="#e6dcc6"
                strokeDasharray="3 4"
              />
              <text x={pad.left - 8} y={y + 3.5} textAnchor="end" fontSize="10" fill="#7c887c">
                {axisMoney(max * tick)}
              </text>
            </g>
          );
        })}

        {data.map((day, index) => {
          const totalH = (day.revenue_cents / max) * innerH;
          const cogsH = (day.cogs_cents / max) * innerH;
          const x = pad.left + index * step + (step - barWidth) / 2;
          const y = pad.top + innerH - totalH;
          const showLabel = data.length <= 12 || index % Math.ceil(data.length / 7) === 0;
          return (
            <g key={day.day}>
              <title>
                {`День ${day.day}: выручка ${money(day.revenue_cents)}, себестоимость ${money(
                  day.cogs_cents,
                )}, продано ${day.units_sold} шт.`}
              </title>
              <rect
                x={x}
                y={y}
                width={barWidth}
                height={Math.max(0, totalH - cogsH)}
                rx={2}
                fill="#2b6a4f"
              />
              <rect
                x={x}
                y={y + Math.max(0, totalH - cogsH)}
                width={barWidth}
                height={Math.max(0, cogsH)}
                rx={2}
                fill="#d9a441"
              />
              {showLabel && (
                <text
                  x={x + barWidth / 2}
                  y={height - 8}
                  textAnchor="middle"
                  fontSize="9.5"
                  fill="#7c887c"
                >
                  {day.day}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      </div>
      <div className="chart-hint">График прокручивается по горизонтали →</div>
    </div>
  );
}

function axisMoney(cents: number) {
  const value = cents / 100;
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1).replace(".", ",")} млн`;
  }
  if (value >= 1000) {
    return `${Math.round(value / 1000)}к`;
  }
  return String(Math.round(value));
}
