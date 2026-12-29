import type { OutletBriefResponse } from "./types";
import { formatMonth, formatShortDate } from "./utils";

export function salesActions(data: OutletBriefResponse) {
  const actions: { title: string; reason: string; prompt: string }[] = [];
  const due = data.commitments.filter(c => c.status === "open")
    .sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
  if (due) {
    actions.push({
      title: due.due_date < data.business_date ? "Resolve the overdue action" : "Check the open commitment",
      reason: `${due.description} · Due ${formatShortDate(due.due_date)}`,
      prompt: "Confirm what is still pending, who owns it and when to check back.",
    });
  }
  const comparison = data.unit_comparison;
  const latest = data.billing.months.find(m => m.month === data.billing.latest_reporting_month);
  const month = formatMonth(latest?.month);
  if (!latest || latest.state === "no_recorded_billing" || latest.units === null) {
    actions.push({
      title: "Check recent orders",
      reason: latest ? `No billing record for ${month}. Sales are unknown.` : "No latest billing month available.",
      prompt: "Ask when the last delivery arrived and which models the shop needs next.",
    });
  } else if (latest.units === 0 || (comparison?.unit_change ?? 0) < 0) {
    actions.push({
      title: latest.units === 0 ? "Discuss restarting orders" : "Find out why orders fell",
      reason: comparison && comparison.decline_pct !== null && comparison.decline_pct > 0
        ? comparison.explanation : `0 units recorded in ${month}.`,
      prompt: "Ask which models slowed down. Check stock gaps, price concerns and competing offers.",
    });
    actions.push({
      title: "Discuss a refill",
      reason: "Check shelf stock before proposing quantities.",
      prompt: "Which models are customers asking for? Agree a quantity and delivery date if the owner is interested.",
    });
  } else {
    const growth = (comparison?.unit_change ?? 0) > 0;
    actions.push({
      title: growth ? "Plan for repeat demand" : "Check replenishment needs",
      reason: growth && comparison ? comparison.explanation : `${latest.units} units recorded in ${month}.`,
      prompt: "Ask which models sold fastest and how many remain. Offer a restock before the next delivery.",
    });
  }
  return actions;
}
