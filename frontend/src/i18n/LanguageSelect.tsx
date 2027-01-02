import { Icon } from "../components/Icons";
import { LANGUAGES } from "./i18n";
import { useLanguageChoice } from "./language";

/** The choice of the language, in the header: a label that is seen and read, and a list. */
export function LanguageSelect() {
  const { language, pending, unavailable, choose } = useLanguageChoice();

  if (choose === null) return null;

  return (
    <div className="language-picker">
      <label htmlFor="language-select">
        <Icon name="globe" />
        <span>{language.t("language.label")}</span>
      </label>
      <select
        aria-busy={pending !== null}
        aria-describedby="language-note"
        autoComplete="off"
        id="language-select"
        onChange={(event) => choose(event.target.value)}
        value={pending ?? language.code}
      >
        {LANGUAGES.map(({ code, name }) => (
          // Each name is written in its own language, whatever the language of the page.
          <option key={code} lang={code} value={code}>
            {name}
          </option>
        ))}
      </select>
      <p className="language-note" hidden={!unavailable} id="language-note" role="status">
        {unavailable ? language.t("language.unavailable") : ""}
      </p>
    </div>
  );
}
