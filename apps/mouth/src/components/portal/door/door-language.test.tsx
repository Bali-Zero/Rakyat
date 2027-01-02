import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
}));

import { DOOR_COPY } from "./door-copy";
import { PortalDoor } from "./PortalDoor";
import { SignInForm } from "./SignInForm";

const LANGUAGES = ["en", "it", "id", "fr", "ru"] as const;

function sentences(value: object, path = ""): Array<[string, string]> {
  return Object.entries(value).flatMap(([key, entry]) =>
    typeof entry === "string"
      ? [[`${path}${key}`, entry] as [string, string]]
      : sentences(entry, `${path}${key}.`),
  );
}

const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();

function browserSpeaks(locale: string) {
  Object.defineProperty(window.navigator, "language", {
    value: locale,
    configurable: true,
  });
}

const openDoor = () =>
  render(
    <PortalDoor>
      <SignInForm />
    </PortalDoor>,
  );

beforeEach(() => {
  document.cookie = "bz_lang=; Max-Age=0; Path=/";
  window.localStorage.clear();
});
afterEach(() => {
  document.cookie = "bz_lang=; Max-Age=0; Path=/";
  browserSpeaks("en-US");
});

describe("the door speaks the client's language", () => {
  it.each(LANGUAGES)("%s has every sentence and placeholder", (language) => {
    const english = new Map(sentences(DOOR_COPY.en));
    const own = new Map(sentences(DOOR_COPY[language]));

    expect([...own.keys()].sort()).toEqual([...english.keys()].sort());
    for (const [key, text] of own) {
      expect(text.trim(), key).not.toBe("");
      expect(placeholders(text), key).toEqual(placeholders(english.get(key)!));
    }
  });

  it.each([
    ["en-GB", "en"],
    ["it-IT", "it"],
    ["id-ID", "id"],
    ["fr-CA", "fr"],
    ["ru-RU", "ru"],
    ["de-DE", "en"],
  ] as const)("a %s browser opens it in %s", (locale, language) => {
    browserSpeaks(locale);
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    openDoor();

    expect(
      screen.getByRole("heading", { name: DOOR_COPY[language].signIn.title }),
    ).toBeInTheDocument();
    expect(document.documentElement.lang).toBe(language);
    // Nobody is signed in: asking the server would bounce the visitor.
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });

  it("keeps the language the person picks, over the browser's", () => {
    browserSpeaks("fr-FR");
    const { unmount } = openDoor();
    fireEvent.change(screen.getByRole("combobox", { name: "Langue" }), {
      target: { value: "ru" },
    });

    const russian = { name: DOOR_COPY.ru.signIn.title };
    expect(screen.getByRole("heading", russian)).toBeInTheDocument();
    expect(document.cookie).toContain("bz_lang=ru");
    unmount();
    openDoor();
    expect(screen.getByRole("heading", russian)).toBeInTheDocument();
  });

  it("translates an error that is already on the screen", () => {
    openDoor();
    fireEvent.submit(screen.getByRole("textbox").closest("form")!);
    expect(screen.getByRole("alert")).toHaveTextContent(
      DOOR_COPY.en.signIn.emailInvalid,
    );
    fireEvent.change(screen.getByRole("combobox", { name: "Language" }), {
      target: { value: "it" },
    });
    expect(screen.getByRole("alert")).toHaveTextContent(
      DOOR_COPY.it.signIn.emailInvalid,
    );
  });

  it.each(["%", "%E0%A4%A", "xx"])(
    "opens with a broken cookie: %s",
    (value) => {
      document.cookie = `bz_lang=${value}; Path=/`;
      browserSpeaks("it-IT");
      openDoor();
      expect(
        screen.getByRole("heading", { name: DOOR_COPY.it.signIn.title }),
      ).toBeInTheDocument();
    },
  );
});
