export function displayValue(value: string | null | undefined): string {
  return value?.trim() || "Not listed";
}

export function formatEventDate(value: string | null | undefined): string {
  if (!value) return "Date to be confirmed";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return value;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return new Intl.DateTimeFormat("en", {
    weekday: "short",
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

export function formatShortDate(value: string | null | undefined): {
  day: string;
  month: string;
} {
  const match = value && /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return { day: "—", month: "DATE" };
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return {
    day: new Intl.DateTimeFormat("en", { day: "2-digit" }).format(date),
    month: new Intl.DateTimeFormat("en", { month: "short" })
      .format(date)
      .toUpperCase(),
  };
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "Time to be confirmed";
  const match = /^(\d{1,2}):(\d{2})$/.exec(value);
  if (!match) return value;
  const hour = Number(match[1]);
  const date = new Date(2000, 0, 1, hour, Number(match[2]));
  return new Intl.DateTimeFormat("en", {
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

export function foodLabel(value: boolean | string | null | undefined): string {
  if (value === true || value === "true") return "Food provided";
  if (value === false || value === "false") return "No food provided";
  return "Food details not listed";
}

export function priceLabel(value: string | null | undefined): string {
  return value?.trim() || "Price not listed";
}
