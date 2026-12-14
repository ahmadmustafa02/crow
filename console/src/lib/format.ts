import type { CaseSummary, DiagnosisLabel, SlaBand, User } from "../api/types";

const ZONE = "Asia/Karachi";
const formatter = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, ...options });

const CLOCK = formatter({ hour: "2-digit", minute: "2-digit", second: "2-digit" });
const DAY_AND_TIME = formatter({
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});
const DAY_KEY = new Intl.DateTimeFormat("en-CA", { timeZone: ZONE });

/** Time of day in Pakistan, e.g. 09:14:02. */
export const clock = (iso: string) => CLOCK.format(new Date(iso));

/** e.g. 29 Oct, 23:59, in Pakistan time. */
export const dayAndTime = (iso: string) => DAY_AND_TIME.format(new Date(iso));

/** The date in Pakistan as a count of days, so that dates can be compared and subtracted. */
export function dayNumber(moment: Date): number {
  return Date.parse(DAY_KEY.format(moment)) / 86_400_000;
}

const THOUSANDTHS = formatter({ fractionalSecondDigits: 3 });

/** The part of a second that clock() leaves out, e.g. .118. */
export const thousandths = (iso: string) =>
  `.${THOUSANDTHS.format(new Date(iso)).padStart(3, "0")}`;

const LONG_DATE = formatter({ weekday: "long", day: "numeric", month: "long", year: "numeric" });

/** e.g. Thursday, 29 October 2026. */
export const longDate = (moment: Date) => LONG_DATE.format(moment);

/** The first letters of the first and the last name. */
export function initials(name: string): string {
  const parts = name.split(" ");
  return `${parts[0]?.charAt(0) ?? ""}${parts.length > 1 ? (parts.at(-1)?.charAt(0) ?? "") : ""}`;
}

export function money(amount: string): string {
  const [rupees = "0", paisa = "00"] = amount.split(".");
  const grouped = rupees.replace(/\B(?=(\d{3})+$)/g, ",");
  return `PKR ${grouped}${/^0*$/.test(paisa) ? "" : `.${paisa}`}`;
}

/** Working time, where a day is 24 hours (BR-38), e.g. 1d 9h or 9h 59m. */
export function duration(seconds: number): string {
  const minutes = Math.floor(Math.abs(seconds) / 60);
  const hours = Math.floor(minutes / 60);
  if (hours >= 24) return `${Math.floor(hours / 24)}d ${hours % 24}h`;
  return hours > 0 ? `${hours}h ${minutes % 60}m` : `${minutes}m`;
}

/** Working time to a case's deadline, e.g. 1d 9h left or 1d 14h over. */
export const timeLeft = ({ remaining_seconds, sla_band }: CaseSummary) =>
  `${duration(remaining_seconds)} ${sla_band === "breached" ? "over" : "left"}`;

/** Time that passed, e.g. 42s. */
export const elapsed = (seconds: number) =>
  seconds < 60 ? `${Math.round(seconds)}s` : duration(seconds);

export const endingIn = (account: string) => `ending ${account.slice(-4)}`;

const WORDS: Record<string, string> = {
  KESTREL: "Kestrel",
  ALFALAH: "Bank Alfalah",
  EASYPAISA: "Easypaisa",
  JAZZCASH: "JazzCash",
  MEEZAN: "Meezan Bank",
  SADAPAY: "SadaPay",
  raast: "Raast",
  onelink: "1LINK",
  onelink_ibft: "1LINK",
  whatsapp: "WhatsApp",
  in_app: "in-app chat",
  sms: "SMS",
  category_a: "Category A",
  category_b: "Category B",
};

/** Turn a stored value such as ``no_fault`` into words. */
export function words(value: string): string {
  if (value in WORDS) return WORDS[value] as string;
  if (value === value.toUpperCase()) return value; // A bank's code, e.g. HBL.
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const BAND_NAMES: Record<SlaBand, string> = {
  breached: "Breached",
  critical: "Critical",
  at_risk: "At risk",
  normal: "Normal",
};

export const ROLE_NAMES: Record<User["role"], string> = {
  officer: "Operations Officer",
  senior_approver: "Senior Approver",
  compliance_manager: "Compliance Manager",
  administrator: "System Administrator",
};

const OUTCOMES: Record<DiagnosisLabel, string> = {
  stuck: "hasn’t arrived",
  reversed: "was returned",
  credited_late: "arrived late",
  duplicate: "may have been charged twice",
  no_fault: "arrived normally",
};

/** One line that says what the case is about. */
export function headline(item: CaseSummary): string {
  if (item.rail === null) return `Complaint from ${item.customer_reference}`;
  const amount = item.amount ? money(item.amount) : "A payment";
  const bank = item.beneficiary_institution ? ` to ${words(item.beneficiary_institution)}` : "";
  const label = item.labels[0];
  return `${amount}${bank} ${label ? OUTCOMES[label] : "is being looked into"}`;
}
