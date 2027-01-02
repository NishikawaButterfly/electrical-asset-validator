import { Fragment } from "react";
import { FALLBACK_LANGUAGE } from "./i18n";
import { useLanguage, type Said } from "./language";

/**
 * What the page says about an error. The sentence of the server is English and is shown as
 * received. On a page in another language it stands in an element that says so, after a
 * heading of the page that names what was refused; on a page in English it is the text.
 */
export function ErrorText({ error }: { error: unknown }) {
  const language = useLanguage();
  const { heading, received, own } = language.errorParts(error);

  return (
    <>
      {heading}
      {heading !== null ? language.gap : null}
      {received !== null && language.code !== FALLBACK_LANGUAGE ? (
        <span dir="auto" lang="en">
          {received}
        </span>
      ) : (
        received
      )}
      {own}
    </>
  );
}

/** Sentences that the page keeps, written one after the other in the language in use. */
export function Sentences({ said }: { said: readonly Said[] }) {
  const language = useLanguage();

  return (
    <>
      {said.map((each, index) => (
        <Fragment key={index}>
          {index > 0 ? language.gap : null}
          {"error" in each ? <ErrorText error={each.error} /> : language.say(each)}
        </Fragment>
      ))}
    </>
  );
}
