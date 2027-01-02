import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import { useLanguage, type Said } from "../i18n/language";
import { Sentences } from "../i18n/Sentences";
import type { SavedMapping } from "../types/api";
import {
  FILE_NAMES,
  applySaved,
  changesSomething,
  describeOffers,
  fits,
  savableMappings,
  type MappingFile,
  type MappingSelections,
} from "../utils/mapping";
import { refusedPanelTypes } from "../utils/panelTypes";

interface SavedMappingsProps {
  files: MappingFile[];
  selections: MappingSelections;
  disabled: boolean;
  /** Who shares the saved mappings and how long the server keeps them. */
  note: Said[];
  onApply: (selections: MappingSelections) => void;
  /** The panel types of the field, where the tab has one. */
  panelTypes?: string[];
  onApplyPanelTypes?: (types: string[]) => void;
  onPanelTypesRefused?: (error: unknown) => void;
  children: ReactNode;
}

/** Each part of the panel has its own status line, next to its buttons. */
type Part = "choose" | "save";

interface QuestionProps {
  text: ReactNode;
  answer: string;
  onAnswer: () => void;
  onCancel: () => void;
}

function Question({ text, answer, onAnswer, onCancel }: QuestionProps) {
  const { t } = useLanguage();
  const cancelRef = useRef<HTMLButtonElement>(null);
  useEffect(() => cancelRef.current?.focus(), []);

  return (
    <div
      aria-labelledby="saved-mapping-question"
      className="saved-mapping__question"
      onKeyDown={(event) => {
        if (event.key === "Escape") onCancel();
      }}
      role="group"
    >
      <span id="saved-mapping-question">{text}</span>
      <button
        className="button button--secondary button--small"
        onClick={onAnswer}
        type="button"
      >
        {answer}
      </button>
      <button
        className="button button--secondary button--small"
        onClick={onCancel}
        ref={cancelRef}
        type="button"
      >
        {t("saved.cancel")}
      </button>
    </div>
  );
}

export function SavedMappings({
  files,
  selections,
  disabled,
  note,
  onApply,
  panelTypes,
  onApplyPanelTypes,
  onPanelTypesRefused,
  children,
}: SavedMappingsProps) {
  const [items, setItems] = useState<SavedMapping[]>([]);
  const [chosenId, setChosenId] = useState<string | null>(null);
  const language = useLanguage();
  const { t } = language;
  // What the panel said, as keys and values: it is written again when the language changes.
  const [status, setStatus] = useState<{ part: Part; said: Said[] } | null>(null);
  const [question, setQuestion] = useState<Part | null>(null);
  const [name, setName] = useState("");
  const [source, setSource] = useState("");
  const [seenFiles, setSeenFiles] = useState(files);
  const busyRef = useRef(false);
  const firstListRef = useRef<AbortController>(null);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);

  // What was said and chosen for other files does not describe these.
  if (files.some(({ inspection }, index) => inspection !== seenFiles[index]?.inspection)) {
    setSeenFiles(files);
    setChosenId(null);
    setStatus(null);
    setQuestion(null);
  }

  useEffect(() => {
    const controller = new AbortController();
    firstListRef.current = controller;
    api
      .listMappings(controller.signal)
      .then((saved) => {
        if (!controller.signal.aborted) setItems(saved);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setStatus({
          part: "choose",
          said: [{ key: "saved.unloaded" }, { error }],
        });
      });
    return () => controller.abort();
  }, []);

  const offers = items
    .filter(
      ({ mapping }) =>
        files.some(({ inspection }) => fits(inspection, mapping)) &&
        changesSomething(files, selections, mapping),
    )
    .sort(
      (one, other) =>
        Object.keys(other.mapping).length - Object.keys(one.mapping).length,
    );
  const chosen = items.find(({ id }) => id === (chosenId ?? offers[0]?.id));
  const savable = savableMappings(files, selections);
  const toSave = savable.find((option) => option.name === source) ?? savable[0];

  const say = (part: Part, ...said: Said[]) => {
    setStatus({ part, said });
    setQuestion(null);
  };

  const once = async (request: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    try {
      await request();
    } finally {
      busyRef.current = false;
    }
  };

  const handleApply = () => {
    if (!chosen) return say("choose", { key: "saved.choose.first" });
    const applied = applySaved(files, selections, chosen);
    setChosenId(chosen.id);
    onApply(applied.selections);
    // A mapping without panel types leaves the field as it is.
    const types = onApplyPanelTypes ? (chosen.panel_types ?? []) : [];
    if (types.length > 0) onApplyPanelTypes?.(types);
    const named: Said[] =
      types.length > 0
        ? [
            {
              key: "saved.panelTypes",
              values: { types: { items: types, pair: "saved.panelTypes.pair" } },
            },
          ]
        : [];
    say("choose", ...applied.report, ...named);
  };

  const handleDelete = () =>
    once(async () => {
      if (!chosen) return;
      let said: Said = { key: "saved.deleted", values: { name: chosen.name } };
      try {
        await api.deleteMapping(chosen.id);
      } catch (error) {
        said = { error };
        if (!(error instanceof ApiError && error.status === 404)) {
          deleteRef.current?.focus();
          return say("choose", said);
        }
      }
      const left = items.filter(({ id }) => id !== chosen.id);
      (left.length > 0 ? deleteRef : nameRef).current?.focus();
      setItems(left);
      setChosenId(null);
      say("choose", said);
    });

  const handleSave = (replace: boolean) =>
    once(async () => {
      if (replace) nameRef.current?.focus();
      if (!toSave) return say("save", { key: "saved.map.first" });
      try {
        const saved = await api.saveMapping(
          name,
          toSave.mapping,
          replace,
          panelTypes,
        );
        // A late answer to the first request would not have this mapping.
        firstListRef.current?.abort();
        // The server may have deleted others since the page listed them.
        const listed = await api.listMappings().catch(() => null);
        setItems(
          (current) =>
            listed ??
            [...current.filter(({ id }) => id !== saved.id), saved].sort(
              (one, other) =>
                one.name.localeCompare(other.name, undefined, {
                  sensitivity: "accent",
                }),
            ),
        );
        setChosenId(saved.id);
        setName("");
        say("save", { key: "saved.saved", values: { name: saved.name } });
      } catch (error) {
        if (onPanelTypesRefused && refusedPanelTypes(error)) {
          onPanelTypesRefused(error);
          return say("save", { key: "saved.refused.panelTypes" });
        }
        say("save", { error });
        if (!replace && error instanceof ApiError && error.status === 409) {
          setQuestion("save");
        }
      }
    });

  const handleNameKey = (event: KeyboardEvent) => {
    if (event.key !== "Enter") return;
    // Japanese and Chinese are typed by composing, and this Enter takes the characters that are
    // offered. Safari ends the composition before it tells the key, which then has this code.
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    // Without this, Enter would start the analysis.
    event.preventDefault();
    void handleSave(false);
  };

  const statusLine = (part: Part) => {
    let said: Said[] = [];
    if (status?.part === part) said = status.said;
    else if (part === "choose" && !status) said = describeOffers(files, offers);
    // The question says it when there is one.
    return (
      <p className="saved-mapping__status" role="status">
        {question === part ? "" : <Sentences said={said} />}
      </p>
    );
  };

  return (
    <>
      {items.length > 0 && (
        <div className="saved-mapping">
          <label htmlFor="saved-mapping-select">{t("saved.select.label")}</label>
          <select
            disabled={disabled}
            id="saved-mapping-select"
            onChange={(event) => {
              setChosenId(event.target.value);
              setQuestion(null);
            }}
            value={chosen?.id ?? ""}
          >
            <option value="">{t("saved.select.none")}</option>
            {items.map((item) => (
              // A name that a user gave.
              <option dir="auto" key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
          <button
            className="button button--secondary button--small"
            disabled={disabled}
            onClick={handleApply}
            type="button"
          >
            {t("saved.apply")}
          </button>
          <button
            className="button button--secondary button--small"
            disabled={disabled}
            onClick={() =>
              chosen
                ? setQuestion("choose")
                : say("choose", { key: "saved.choose.first" })
            }
            ref={deleteRef}
            type="button"
          >
            {t("saved.delete")}
          </button>
        </div>
      )}
      {question === "choose" && chosen && (
        <Question
          answer={t("saved.delete.answer")}
          onAnswer={() => void handleDelete()}
          onCancel={() => {
            setQuestion(null);
            deleteRef.current?.focus();
          }}
          text={t("saved.delete.question", { name: chosen.name })}
        />
      )}
      {statusLine("choose")}
      {children}
      <div className="saved-mapping">
        {savable.length > 1 && (
          <>
            <label htmlFor="saved-mapping-source">{t("saved.source.label")}</label>
            <select
              disabled={disabled}
              id="saved-mapping-source"
              onChange={(event) => setSource(event.target.value)}
              value={toSave?.name}
            >
              {savable.map((option) => (
                <option key={option.name} value={option.name}>
                  {option.name === "file" ? "" : t(FILE_NAMES[option.name])}
                </option>
              ))}
            </select>
          </>
        )}
        <label htmlFor="saved-mapping-name">{t("saved.name.label")}</label>
        <input
          aria-describedby="saved-mapping-note"
          autoComplete="off"
          disabled={disabled}
          id="saved-mapping-name"
          onChange={(event) => {
            setName(event.target.value);
            // A question about the earlier name is no answer for this one.
            if (question === "save") say("save");
          }}
          onKeyDown={handleNameKey}
          placeholder={t("saved.name.placeholder")}
          ref={nameRef}
          type="text"
          value={name}
        />
        <button
          className="button button--secondary button--small"
          disabled={disabled}
          onClick={() => void handleSave(false)}
          type="button"
        >
          {t("saved.save")}
        </button>
      </div>
      {question === "save" && status && (
        <Question
          answer={t("saved.replace.answer")}
          onAnswer={() => void handleSave(true)}
          onCancel={() => {
            say("save");
            nameRef.current?.focus();
          }}
          text={
            <>
              <Sentences said={status.said} />
              {language.gap}
              {t("saved.replace.question")}
            </>
          }
        />
      )}
      {statusLine("save")}
      <p className="saved-mapping__note" id="saved-mapping-note">
        {note.map(language.say).join(language.gap)}
      </p>
    </>
  );
}
