import type { ReactNode } from "react";
import { useLanguage } from "../i18n/language";

interface MetricCardProps {
  label: string;
  value: number | string;
  hint?: string;
  icon?: ReactNode;
  tone?: "neutral" | "positive" | "negative" | "warning" | "info";
}

export function MetricCard({
  label,
  value,
  hint,
  icon,
  tone = "neutral",
}: MetricCardProps) {
  const language = useLanguage();

  return (
    <article className={`metric-card metric-card--${tone}`}>
      <div className="metric-card__topline">
        <span>{label}</span>
        {icon}
      </div>
      <strong>{typeof value === "number" ? language.number(value) : value}</strong>
      {hint && <small>{hint}</small>}
    </article>
  );
}
