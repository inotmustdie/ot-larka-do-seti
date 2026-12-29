export interface StockItem {
  product_id: number;
  name: string;
  emoji: string;
  category: string;
  qty: number;
  price_cents: number;
  cost_cents: number;
  margin_cents: number;
  margin_pct: number;
  weight: number;
  signal: string;
  low: boolean;
}

export interface DayStat {
  day: number;
  revenue_cents: number;
  cogs_cents: number;
  units_sold: number;
  lost_units: number;
  customers: number;
}

export interface UpgradeInfo {
  to: string;
  to_label: string;
  cost_cents: number;
  can_afford: boolean;
  new_capacity: number;
  new_rent_cents: number;
  new_demand_mult: number;
  unlock_products: number;
}

export interface Store {
  id: number;
  name: string;
  city: string;
  tier: string;
  tier_label: string;
  cash_cents: number;
  rent_cents: number;
  capacity: number;
  used_capacity: number;
  demand_mult: number;
  opened_day: number;
  stock: StockItem[];
  today: DayStat | null;
  series: DayStat[];
  upgrade: UpgradeInfo | null;
}

export interface Rule {
  id: number;
  store_id: number;
  product_id: number | null;
  threshold: number;
  order_qty: number;
  enabled: number;
  created_day: number;
  last_triggered_day: number | null;
  triggers: number;
  product_name: string | null;
  product_emoji: string | null;
  store_name: string;
}

export interface GameEvent {
  id: number;
  day: number;
  kind: string;
  message: string;
}

export interface AdaptLog {
  id: number;
  day: number;
  store_id: number;
  product_id: number;
  old_weight: number;
  new_weight: number;
  reason: string;
  data_json: string;
  name: string;
  emoji: string;
  store_name: string;
}

export interface TierInfo {
  label: string;
  rent_cents: number;
  capacity: number;
  demand_mult: number;
  upgrade_cost_cents: number | null;
  upgrade_to: string | null;
}

export interface GameState {
  day: number;
  seed: string;
  pocket_cents: number;
  revenue_total_cents: number;
  revenue_today_cents: number;
  lost_today: number;
  cash_total_cents: number;
  stores: Store[];
  rules: Rule[];
  events: GameEvent[];
  adaptation_log: AdaptLog[];
  can_open_store: boolean;
  new_store_cost_cents: number;
  tiers: Record<string, TierInfo>;
}

export interface CatalogItem {
  id: number;
  sku: string;
  name: string;
  category: string;
  emoji: string;
  cost_cents: number;
  price_cents: number;
  base_price_cents: number;
  base_demand: number;
  min_tier: string;
  available: boolean;
  qty: number;
}

export interface Catalog {
  tier: string;
  items: CatalogItem[];
  categories: string[];
  delivery_fee_cents: number;
  free_delivery_from_cents: number;
  chain_discount: number;
}

export interface DaySummary {
  day: number;
  revenue_cents: number;
  lost_units: number;
  stores: {
    store_id: number;
    revenue_cents: number;
    cogs_cents: number;
    units_sold: number;
    lost_units: number;
    customers: number;
  }[];
}

export interface AdvanceResult {
  day: number;
  days: DaySummary[];
  state: GameState;
}

export interface OperationItem {
  product_id: number;
  name: string;
  emoji: string;
  qty: number;
  unit_cents: number;
  amount_cents: number;
}

export interface Operation {
  id: number;
  day: number;
  ts: string;
  type: string;
  store_id: number | null;
  store_name: string;
  amount_cents: number;
  note: string;
  items: OperationItem[];
}

export interface OperationsPage {
  items: Operation[];
  total: number;
  net_cents: number;
  page: number;
  limit: number;
  pages: number;
}

export interface Summary {
  totals: {
    revenue_cents: number;
    cogs_cents: number;
    gross_cents: number;
    rent_cents: number;
    operating_result_cents: number;
    supplies_cents: number;
    capex_cents: number;
    withdrawn_cents: number;
    pocket_cents: number;
    units_sold: number;
    lost_units: number;
    days_played: number;
    cash_total_cents: number;
  };
  series: DayStat[];
  top_products: {
    name: string;
    emoji: string;
    category: string;
    qty: number;
    revenue_cents: number;
    profit_cents: number;
  }[];
  dead_stock: {
    store_id: number;
    store_name: string;
    name: string;
    emoji: string;
    qty: number;
    price_cents: number;
  }[];
}

export interface ReconcileFlow {
  type: string;
  label: string;
  amount_cents: number;
}

export interface ReconcileStore {
  store_id: number;
  store_name: string;
  initial_cents: number;
  flows: ReconcileFlow[];
  computed_cash_cents: number;
  stored_cash_cents: number;
  cash_diff_cents: number;
  stock_mismatches: {
    product_id: number;
    name: string;
    ledger_qty: number;
    stock_qty: number;
    diff: number;
  }[];
  ok: boolean;
}

export interface Reconcile {
  ok: boolean;
  stores: ReconcileStore[];
}
