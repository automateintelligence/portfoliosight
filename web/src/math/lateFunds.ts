import type { Tensor } from "../api/tensor";

/** How many of the funds in use last closed before the results' date, and the oldest of those days. */
export type LateFunds = { count: number; of: number; oldest: string };

/** Each fund in use whose last close is before the results' date, with its own day (ISO). */
export function lateDays({ asof, universe }: Pick<Tensor, "asof" | "universe">): Map<string, string> {
  const day = new Map<string, string>();
  for (const f of universe.funds) if (f.last_close_date && f.last_close_date < asof) day.set(f.id, f.last_close_date);
  return day;
}

export function lateFunds(tensor: Pick<Tensor, "asof" | "universe">): LateFunds | null {
  const days = [...lateDays(tensor).values()].sort();
  return days.length === 0 ? null : { count: days.length, of: tensor.universe.funds.length, oldest: days[0] };
}
