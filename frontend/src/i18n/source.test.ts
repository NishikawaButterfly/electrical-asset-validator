/// <reference types="node" />
// No sentence of the page is written in its source: each one is an entry of the English
// language file. This test reads the source as the compiler does and looks for text.
import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

const SOURCE = join(import.meta.dirname, "..");

// What is not the page: the tests, what only they load, and the language files themselves.
const NOT_THE_PAGE = /(\.test\.tsx?|[\\/]test[\\/].*|[\\/]same-as-english\.ts|\.d\.ts)$/;

// Attributes of an element that never hold text for a reader: names, addresses and settings.
const NOT_TEXT = new Set([
  "accept",
  "aria-controls",
  "aria-describedby",
  "aria-hidden",
  "aria-labelledby",
  "aria-live",
  "autoComplete",
  "className",
  "cx",
  "cy",
  "d",
  "dir",
  "fill",
  "height",
  "href",
  "htmlFor",
  "id",
  "key",
  "kind",
  "lang",
  "name",
  "r",
  "role",
  "stroke",
  "strokeLinecap",
  "strokeLinejoin",
  "strokeWidth",
  "tone",
  "type",
  "value",
  "view",
  "viewBox",
  "width",
]);

// Strings of the source that read as words and are not text of the page, each with its reason.
const MAY_STAY = new Map([
  // How the code names the two files of a comparison. The words shown are entries.
  ["before file", "the name of a file of a comparison in the code"],
  ["after file", "the name of a file of a comparison in the code"],
  // Names that the browser and the API give.
  ["Content-Type", "the name of a header"],
  ["Bearer", "the scheme of the header that carries the token"],
  ["Escape", "the name of a key"],
  ["Enter", "the name of a key"],
  ["ApiError", "the name of an error"],
  ["AbortError", "the name of an error"],
  // The names of the selector. Each is written in its own language on every page.
  ["English", "the name of a language"],
  ["Español", "the name of a language"],
  ["Deutsch", "the name of a language"],
  ["Polski", "the name of a language"],
  ["Français", "the name of a language"],
  ["Русский", "the name of a language"],
]);

const LETTER = /\p{L}/u;
// Two words, or one word that begins with a capital: what a sentence or a label looks like.
const READS_AS_TEXT = /\p{L}{2,}\s+\p{L}{2,}|^\p{Lu}\p{Ll}+/u;

function filesOf(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) return filesOf(path);
    return /\.tsx?$/.test(entry.name) && !NOT_THE_PAGE.test(path) ? [path] : [];
  });
}

function literalParts(node: ts.Node): string[] {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return [node.text];
  if (ts.isTemplateExpression(node)) {
    return [node.head.text, ...node.templateSpans.map((span) => span.literal.text)];
  }
  return [];
}

/** The strings that an expression can give as text: its branches, not its conditions. */
function shown(node: ts.Expression): string[] {
  if (ts.isParenthesizedExpression(node)) return shown(node.expression);
  if (ts.isConditionalExpression(node)) return [...shown(node.whenTrue), ...shown(node.whenFalse)];
  if (ts.isBinaryExpression(node)) {
    const operator = node.operatorToken.kind;
    if (operator === ts.SyntaxKind.AmpersandAmpersandToken) return shown(node.right);
    if (
      operator === ts.SyntaxKind.BarBarToken ||
      operator === ts.SyntaxKind.QuestionQuestionToken ||
      operator === ts.SyntaxKind.PlusToken
    ) {
      return [...shown(node.left), ...shown(node.right)];
    }
    return [];
  }
  return literalParts(node);
}

/** Every text that a file of the page writes itself, each with its line. */
function literalsOf(path: string): string[] {
  return literalsIn(path, readFileSync(path, "utf8"));
}

function literalsIn(path: string, text: string): string[] {
  const source = ts.createSourceFile(
    path,
    text,
    ts.ScriptTarget.Latest,
    true,
    path.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
  const found: string[] = [];
  const report = (node: ts.Node, text: string) => {
    if (MAY_STAY.has(text.trim())) return;
    const { line } = source.getLineAndCharacterOfPosition(node.getStart());
    const file = relative(SOURCE, path).replace(/\\/g, "/");
    found.push(`${file}:${line + 1}: ${text.trim()}`);
  };

  const visit = (node: ts.Node): void => {
    // The name of a module is not text.
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) return;
    if (ts.isJsxText(node)) {
      if (LETTER.test(node.text)) report(node, node.text);
      return;
    }
    if (ts.isJsxAttribute(node)) {
      const name = node.name.getText();
      if (NOT_TEXT.has(name) || node.initializer === undefined) return;
      if (ts.isStringLiteral(node.initializer)) {
        if (LETTER.test(node.initializer.text)) report(node, node.initializer.text);
        return;
      }
      // A string among the results of an expression is text as well, one small word included.
      if (ts.isJsxExpression(node.initializer) && node.initializer.expression) {
        for (const text of shown(node.initializer.expression)) {
          if (LETTER.test(text)) report(node, text);
        }
      }
    }
    // An expression among the children of an element is drawn as text.
    if (
      ts.isJsxExpression(node) &&
      node.expression &&
      (ts.isJsxElement(node.parent) || ts.isJsxFragment(node.parent))
    ) {
      for (const text of shown(node.expression)) {
        if (LETTER.test(text)) report(node, text);
      }
    }
    for (const text of literalParts(node)) {
      // A key of the language file and a name of the code have no space and no capital.
      if (READS_AS_TEXT.test(text)) report(node, text);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return [...new Set(found)];
}

describe("the source of the page", () => {
  it("is read by this test", () => {
    const names = filesOf(SOURCE).map((path) => relative(SOURCE, path).replace(/\\/g, "/"));
    expect(names).toContain("App.tsx");
    expect(names).toContain("components/IssueTable.tsx");
    expect(names).toContain("utils/mapping.ts");
    expect(names).toContain("i18n/LanguageSelect.tsx");
    expect(names.filter((name) => /test/.test(name))).toEqual([]);
  });

  it("holds no sentence: each one is an entry of the English language file", () => {
    expect(filesOf(SOURCE).flatMap(literalsOf)).toEqual([]);
  });

  it("names every language of the selector in its own language", () => {
    // These names are the one text that the source holds: they are the same on every page.
    const logic = readFileSync(join(SOURCE, "i18n", "i18n.ts"), "utf8");
    const names = [...logic.matchAll(/name: "([^"]+)"/g)].map((match) => match[1]);
    expect(names).toEqual([
      "English",
      "Español",
      "简体中文",
      "العربية",
      "Deutsch",
      "हिन्दी",
      "ไทย",
      "Polski",
      "Français",
      "Русский",
      "日本語",
    ]);
  });

  it("finds a sentence where one is written", () => {
    // The walk is tried on a source that has text of each kind, so that it cannot pass blind.
    const written = [
      'import { thing } from "./some module";',
      'const label = "Run validation";',
      "const note = `Deleted ${name} from the list.`;",
      'const one = "Cancel";',
      'const key = "saved.fits.this";',
      'const file = "before file";',
      "export const View = () => (",
      '  <p aria-label="Files compared" className="two words" title={title}>',
      "    Ready to validate",
      '    {count === 1 ? "issue" : "issues"}',
      '    {row ?? "—"}',
      "    <input aria-label={`remove ${file.name}`}",
      '      placeholder={search === "all" ? "find" : t("findings.search")}',
      '      title={"opening"} className={wide ? "wide" : "narrow"} />',
      "  </p>",
      ");",
    ].join("\n");
    expect(literalsIn(join(SOURCE, "written.tsx"), written)).toEqual([
      "written.tsx:2: Run validation",
      "written.tsx:3: Deleted",
      "written.tsx:3: from the list.",
      "written.tsx:4: Cancel",
      "written.tsx:8: Files compared",
      "written.tsx:9: Ready to validate",
      "written.tsx:10: issue",
      "written.tsx:10: issues",
      // A single word in small letters too, where an attribute is a text for the reader.
      "written.tsx:12: remove",
      "written.tsx:13: find",
      "written.tsx:14: opening",
    ]);
  });
});
