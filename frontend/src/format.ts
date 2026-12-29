export const nbsp = "\u00A0";

export function money(cents: number, opts: { sign?: boolean; compact?: boolean } = {}) {
  const value = cents / 100;
  const sign = opts.sign && cents > 0 ? "+" : "";
  if (opts.compact && Math.abs(value) >= 10000) {
    const thousands = value / 1000;
    return `${sign}${thousands.toFixed(thousands >= 100 ? 0 : 1).replace(".", ",")}${nbsp}тыс${nbsp}₽`;
  }
  const formatted = Math.abs(value).toLocaleString("ru-RU", {
    maximumFractionDigits: 0,
  });
  return `${value < 0 ? "−" : sign}${formatted}${nbsp}₽`;
}

export function rubles(cents: number) {
  return Math.round(cents / 100);
}

export function qty(n: number) {
  return n.toLocaleString("ru-RU");
}

export function pct(n: number) {
  return `${n.toLocaleString("ru-RU", { maximumFractionDigits: 1 })}%`;
}

export function dayLabel(day: number) {
  if (day === 0) return "до открытия";
  return `день ${day}`;
}

export function plural(n: number, one: string, few: string, many: string) {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return few;
  return many;
}

export const TIER_ICON: Record<string, string> = {
  kiosk: "🏪",
  shop: "🏬",
  chain: "🏙️",
};

export const OP_LABEL: Record<string, string> = {
  opening: "Стартовый остаток",
  sale: "Продажа",
  supply: "Закупка",
  auto_supply: "Автозакупка",
  rent: "Аренда",
  capex: "Расширение",
  withdraw: "Изъятие",
  transfer_in: "Перевод +",
  transfer_out: "Перевод −",
  adjust: "Корректировка",
};
