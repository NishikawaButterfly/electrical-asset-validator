// The entries of a language file that may read as the English ones do: names, acronyms, units
// and marks. "all" holds for every language. Add an entry under a language with the reason.
export const SAME_AS_ENGLISH: Record<string, string[]> = {
  all: [
    // The name of the product, which stays in Latin letters.
    "document.title",
    "brand.name",
    "footer.name",
    // Two names and an arrow between them. A language written from right to left turns it.
    "recent.files",
    // Marks between values, with no word. A language with other marks writes its own.
    "list.pair",
    "saved.panelTypes.pair",
    "mapping.row.files",
  ],
  // "error" is the Spanish word.
  es: ["severity.error"],
  "zh-Hans": [],
  ar: [],
  // "Status" is the German word.
  de: ["changes.column.status"],
  hi: [],
  th: [],
  // "Status" is the Polish word.
  pl: ["changes.column.status"],
  // "Message" and "Suggestion" are the French words.
  fr: ["findings.column.message", "findings.column.suggestion"],
  ru: [],
  ja: [],
};
