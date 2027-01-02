import type { TextKey } from "../i18n/language";
import type { ValidationSummary } from "../types/api";

/** How the page shows a decision. Each look has an icon of its own, and not only a colour. */
export type DecisionLook = "error" | "warning" | "success";

type Decided = Pick<ValidationSummary, "can_be_accepted" | "metrics">;

/**
 * The look of the decision of a run. The API says whether the register can be accepted, and
 * the page does not work that out again. A register that still has a warning to review does
 * not get the look of a success.
 */
export function decisionLook({ can_be_accepted, metrics }: Decided): DecisionLook {
  if (!can_be_accepted) return "error";
  return metrics.warning_count > 0 ? "warning" : "success";
}

/** The entry with the wording of the decision. */
export function decisionKey({ can_be_accepted }: Pick<Decided, "can_be_accepted">): TextKey {
  return can_be_accepted ? "result.decision.yes" : "result.decision.no";
}
