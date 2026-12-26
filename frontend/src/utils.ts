import type {
  BillingMonthState,
  BdmSummary,
  DueState,
  OutcomeTag,
  PhoneStatus,
  TerritoryStatus,
  VisitSource,
} from "./types";

const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

function parseIsoDate(value: string): Date {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, (month ?? 1) - 1, day ?? 1));
}

export function formatIsoDate(value: string | null | undefined): string {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return value;
  const day = Number(match[3]);
  const monthIndex = Number(match[2]) - 1;
  const year = match[1];
  return `${String(day).padStart(2, "0")} ${MONTH_NAMES[monthIndex] ?? match[2]} ${year}`;
}

export function formatShortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return value;
  const date = parseIsoDate(value);
  if (Number.isNaN(date.getTime())) return value;
  const month = MONTH_NAMES[date.getUTCMonth()].slice(0, 3);
  return `${String(date.getUTCDate()).padStart(2, "0")} ${month} ${date.getUTCFullYear()}`;
}

export function formatMonth(value: string | null | undefined): string {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})$/.exec(value);
  if (!match) return value;
  const monthIndex = Number(match[2]) - 1;
  const month = MONTH_NAMES[monthIndex]?.slice(0, 3) ?? match[2];
  return `${month} ${match[1]}`;
}

export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatInr(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `₹${value.toLocaleString("en-IN")}`;
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return value.toLocaleString("en-IN");
}

export function formatPhone(phone: string | null, status: PhoneStatus, raw?: string): string {
  if (phone && status === "valid") return phone;
  if (status === "placeholder") return "Placeholder value in source (no usable phone)";
  if (status === "missing") return "Not recorded";
  if (status === "invalid") return `Not usable (source: ${raw || "invalid"})`;
  return raw || "Not recorded";
}

export function statusTone(status: string | null): "good" | "warn" | "bad" | "neutral" {
  switch (status) {
    case "Active":
      return "good";
    case "Dormant":
      return "warn";
    case "Hold":
    case "Inactive":
      return "bad";
    default:
      return "neutral";
  }
}

export function billingStateLabel(state: BillingMonthState): string {
  switch (state) {
    case "recorded":
      return "Recorded";
    case "explicit_zero":
      return "Explicit zero";
    case "no_recorded_billing":
      return "No recorded billing";
  }
}

export function dueStateLabel(state: DueState, daysUntilDue: number | null): string {
  switch (state) {
    case "overdue": {
      const days = Math.abs(daysUntilDue ?? 0);
      return days === 1 ? "Overdue by 1 day" : `Overdue by ${days} days`;
    }
    case "due_today":
      return "Due today";
    case "upcoming":
      return daysUntilDue === 1 ? "Due tomorrow" : `Due in ${daysUntilDue} days`;
    case "completed":
      return "Completed";
  }
}

export function sourceLabel(source: VisitSource | null): string {
  if (source === "demo_app") return "Demo app visit";
  if (source === "historical_import") return "Imported historical record";
  return "No recorded visit";
}

export function territoryStatusLabel(status: TerritoryStatus): string {
  switch (status) {
    case "assigned":
      return "Assigned by town";
    case "unmatched_town":
      return "Unassigned · town not matched";
    case "no_bdm_for_town":
      return "Unassigned · no BDM for town";
    case "ambiguous_territory":
      return "Unassigned · multiple BDMs claim town";
  }
}

export function accessBasisLabel(basis: string): string {
  switch (basis) {
    case "territory":
      return "Territory outlet (normalized town mapping)";
    case "previously_visited":
      return "Outside your territory · you have an imported visit record here";
    case "commitment_or_demo_visit":
      return "Outside your territory · you have a demo follow-up or visit here";
    default:
      return basis;
  }
}

export function scopeBasisShort(basis: string): string {
  switch (basis) {
    case "territory":
      return "My territory";
    case "previously_visited":
      return "Cross-territory · previously visited";
    case "commitment_or_demo_visit":
      return "Cross-territory · demo follow-up";
    default:
      return basis;
  }
}

export function phoneStatusLabel(status: PhoneStatus): string {
  switch (status) {
    case "valid":
      return "usable";
    case "placeholder":
      return "placeholder";
    case "missing":
      return "missing";
    case "invalid":
      return "invalid";
  }
}

export function outcomeLabel(tag: OutcomeTag | null, tags: { value: OutcomeTag; label: string }[]): string {
  if (!tag) return "No outcome tag";
  return tags.find((item) => item.value === tag)?.label ?? tag;
}

export function bdmDisplayName(bdm: BdmSummary): string {
  return bdm.name || bdm.bdm_code;
}

export function pluralize(count: number, singular: string, plural?: string): string {
  return `${count} ${count === 1 ? singular : plural ?? `${singular}s`}`;
}

export function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

export function addDaysIso(value: string, days: number): string {
  const date = parseIsoDate(value);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
