import { useQuery } from "@tanstack/react-query";
import { fetchHealth, fetchScams, fetchStats, type ScamCampaign } from "@/lib/api";

export const useScams = () => useQuery({ queryKey: ["scams"], queryFn: fetchScams, refetchInterval: 6000 });
export const useStats = () => useQuery({ queryKey: ["stats"], queryFn: fetchStats, refetchInterval: 8000 });
export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: fetchHealth, refetchInterval: 30000, retry: 0 });

export const WARN_AT = 2; // distinct reporters before a district is warned (SCAM_WARN_AT in the worker)

export function ago(epochSeconds: number) {
  const s = Math.max(0, Date.now() / 1000 - epochSeconds);
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export function isSpreading(c: ScamCampaign) {
  return c.phones >= WARN_AT;
}

export function inr(n: number | null | undefined, digits = 4) {
  return n == null ? undefined : `₹${Number(n).toFixed(digits)}`;
}
