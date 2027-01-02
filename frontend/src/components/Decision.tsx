import { useLanguage } from "../i18n/language";
import type { ValidationResult, ValidationSummary } from "../types/api";
import { decisionKey, decisionLook, type DecisionLook } from "../utils/decision";
import { Icon } from "./Icons";

const ICONS = {
  error: "x",
  warning: "warning",
  success: "check",
} as const satisfies Record<DecisionLook, string>;

/** Whether the register of a result can be accepted, and what that rests on. */
export function Decision({ result }: { result: ValidationResult }) {
  const language = useLanguage();
  const { t } = language;
  const { error_count: errors, warning_count: warnings, issues_truncated: cut } = result.metrics;
  const look = decisionLook(result);

  let reason = t("result.decision.clean");
  if (look === "error") reason = language.plural("result.decision.errors", errors);
  if (look === "warning") reason = language.plural("result.decision.warnings", warnings);

  return (
    <div className={`decision decision--${look}`}>
      <span className="decision__icon">
        <Icon name={ICONS[look]} />
      </span>
      <div>
        <h3>{t(decisionKey(result))}</h3>
        <p>{reason}</p>
        {cut && (
          <p>
            {t("result.decision.cut", {
              found: language.number(errors),
              // Counted in the list itself: how many errors it has room for is not fixed.
              listed: language.number(
                result.issues.filter((issue) => issue.severity === "error").length,
              ),
            })}
          </p>
        )}
      </div>
    </div>
  );
}

/** The same decision for a run in the list of the runs. */
export function DecisionPill({ run }: { run: ValidationSummary }) {
  const { t } = useLanguage();
  const look = decisionLook(run);

  return (
    <span className={`decision-pill decision-pill--${look}`}>
      <Icon name={ICONS[look]} />
      <span>{t(decisionKey(run))}</span>
    </span>
  );
}
