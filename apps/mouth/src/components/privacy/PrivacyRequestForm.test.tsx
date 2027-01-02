import { fireEvent, render, screen } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LOCALES } from "@/i18n/types";
import { PrivacyRequestForm } from "./PrivacyRequestForm";
import { REQUEST_COPY, REQUEST_KINDS } from "./request-copy";

const { post } = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { post } }));

const RECEIPT = {
  reference: "DR-7K3M9QXA",
  due_at: "2027-01-19T04:30:00+00:00",
};
const answer = (status: number, body: unknown = RECEIPT) =>
  vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
const fill = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) =>
  fireEvent.submit(screen.getByRole("button", { name }).closest("form")!);

beforeEach(() => post.mockReset());

describe("PrivacyRequestForm", () => {
  it("sends a visitor's request and shows its number and its deadline in Bali time", async () => {
    const fetched = answer(201);
    vi.stubGlobal("fetch", fetched);
    render(<PrivacyRequestForm />);
    fill("What do you want to ask?", "delete");
    fill("Your full name", "Contoh Orang");
    fill("Phone or WhatsApp", "+62 812 0000 0001");
    fill("Your request", "Please delete my old file.");
    press("Send the request");

    const receipt = await screen.findByRole("status");
    expect(receipt).toHaveTextContent("DR-7K3M9QXA");
    expect(receipt).toHaveTextContent("19 January 2027 at 12:30, Bali time");
    const [url, init] = fetched.mock.calls[0];
    expect(url).toBe("/api/public/privacy-requests");
    expect(JSON.parse(init.body)).toEqual({
      kind: "delete",
      details: "Please delete my old file.",
      language: "en",
      name: "Contoh Orang",
      email: null,
      phone: "+62 812 0000 0001",
      on_behalf_of: "self",
    });
  });

  it("asks for a way to answer before it sends anything", () => {
    const fetched = answer(201);
    vi.stubGlobal("fetch", fetched);
    render(<PrivacyRequestForm />);
    fill("Your full name", "Contoh Orang");
    fill("Your request", "Which data do you keep?");
    press("Send the request");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Leave an e-mail or a phone number",
    );
    expect(fetched).not.toHaveBeenCalled();
  });

  it.each([
    [422, "Check your name, e-mail and phone"],
    [429, "Too many requests at once"],
    [403, "The request was not sent"],
    [502, "We cannot tell if your request arrived"],
  ])(
    "says so when the server answers %i, and keeps the text",
    async (status, words) => {
      vi.stubGlobal("fetch", answer(status, {}));
      render(<PrivacyRequestForm />);
      fill("Your full name", "Contoh Orang");
      fill("E-mail", "orang@example.com");
      fill("Your request", "Which data do you keep?");
      press("Send the request");
      expect(await screen.findByRole("alert")).toHaveTextContent(words);
      expect(screen.getByLabelText("Your request")).toHaveValue(
        "Which data do you keep?",
      );
    },
  );

  it("does not say that a request was not sent when no answer came back", async () => {
    const fetched = vi.fn().mockRejectedValue(new TypeError("network"));
    vi.stubGlobal("fetch", fetched);
    render(<PrivacyRequestForm />);
    fill("Your full name", "Contoh Orang");
    fill("E-mail", "orang@example.com");
    fill("Your request", "Which data do you keep?");
    press("Send the request");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("We cannot tell if your request arrived");
    expect(alert).toHaveTextContent("privacy@balizero.com");
    expect(fetched.mock.calls[0][1].signal).toBeInstanceOf(AbortSignal);
  });

  it("cannot be sent by the browser itself before the page is ready", () => {
    const page = document.createElement("div");
    page.innerHTML = renderToString(<PrivacyRequestForm />);
    expect(page.querySelector("form")).toHaveAttribute("method", "post");
    expect(page.querySelector("button")).toBeDisabled();
    render(<PrivacyRequestForm />);
    expect(
      screen.getByRole("button", { name: "Send the request" }),
    ).toBeEnabled();
  });

  it("takes a phone number as it is copied from a page", async () => {
    const fetched = answer(201);
    vi.stubGlobal("fetch", fetched);
    render(<PrivacyRequestForm />);
    fill("Your full name", "Contoh Orang");
    fill("Phone or WhatsApp", "+62\u00a0812\u20110000\u20130001");
    fill("Your request", "Which data do you keep?");
    expect(screen.getByLabelText("Phone or WhatsApp")).toBeValid();
    press("Send the request");
    await screen.findByRole("status");
    expect(JSON.parse(fetched.mock.calls[0][1].body).phone).toBe(
      "+62 812-0000-0001",
    );
  });

  it("takes a phone number with the marks a contact app adds around it", async () => {
    const fetched = answer(201);
    vi.stubGlobal("fetch", fetched);
    render(<PrivacyRequestForm />);
    fill("Your full name", "Contoh Orang");
    fill(
      "Phone or WhatsApp",
      "\u200e\u202a+62 812\u22120000\u22120001\u202c\u2069",
    );
    fill("Your request", "Which data do you keep?");
    expect(screen.getByLabelText("Phone or WhatsApp")).toBeValid();
    press("Send the request");
    await screen.findByRole("status");
    expect(JSON.parse(fetched.mock.calls[0][1].body).phone).toBe(
      "+62 812-0000-0001",
    );
  });

  it("does not count marks alone as a way to answer", () => {
    const fetched = answer(201);
    vi.stubGlobal("fetch", fetched);
    render(<PrivacyRequestForm />);
    fill("Your full name", "Contoh Orang");
    fill("Phone or WhatsApp", "\u202a\u202c\u202a\u202c\u202a\u202c");
    fill("Your request", "Which data do you keep?");
    press("Send the request");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Leave an e-mail or a phone number",
    );
    expect(fetched).not.toHaveBeenCalled();
  });

  it("still refuses a phone number with letters", () => {
    render(<PrivacyRequestForm />);
    fill("Phone or WhatsApp", "call me please");
    expect(screen.getByLabelText("Phone or WhatsApp")).toBeInvalid();
  });

  it("on the portal promises no check of who is asking, and points to the list", async () => {
    post.mockRejectedValueOnce(new TypeError("network"));
    post.mockResolvedValue(RECEIPT);
    render(<PrivacyRequestForm portal />);
    fill("Your request", "A copy of my data");
    press("Send the request");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "If you do not find it further down this page, please send it again",
    );
    press("Send the request");
    const receipt = await screen.findByRole("status");
    expect(receipt).toHaveTextContent("Your login already tells us who is");
    expect(receipt).not.toHaveTextContent("that it is really you");
  });

  it("sends no request without words", () => {
    const fetched = answer(201);
    vi.stubGlobal("fetch", fetched);
    render(<PrivacyRequestForm />);
    fill("Your full name", "Contoh Orang");
    fill("E-mail", "orang@example.com");
    fill("Your request", "     ");
    press("Send the request");
    expect(screen.getByRole("alert")).toHaveTextContent("in a few words");
    expect(fetched).not.toHaveBeenCalled();
  });

  it("takes the keyboard to the receipt, and back to the form", async () => {
    post.mockResolvedValue(RECEIPT);
    render(<PrivacyRequestForm portal />);
    expect(document.body).toHaveFocus();
    fill("Your request", "A copy of my data");
    press("Send the request");
    expect(await screen.findByRole("status")).toHaveFocus();
    fireEvent.click(
      screen.getByRole("button", { name: "Send another request" }),
    );
    expect(screen.getByLabelText("What do you want to ask?")).toHaveFocus();
  });

  it("on the portal asks only for the request, and sends no name", async () => {
    post.mockResolvedValue(RECEIPT);
    render(<PrivacyRequestForm portal />);
    expect(screen.queryByLabelText("Your full name")).toBeNull();
    fill("Your request", "A copy of my data");
    press("Send the request");
    await screen.findByRole("status");
    expect(post).toHaveBeenCalledWith("/api/portal/privacy-requests", {
      kind: "access",
      details: "A copy of my data",
      language: "en",
    });
  });

  it("is whole in every language of the site", () => {
    const shape = (value: unknown): unknown =>
      value && typeof value === "object"
        ? Object.fromEntries(
            Object.entries(value).map(([key, inner]) => [key, shape(inner)]),
          )
        : Boolean(value);
    for (const locale of LOCALES) {
      const copy = REQUEST_COPY[locale];
      expect(shape(copy)).toEqual(shape(REQUEST_COPY.en));
      expect(Object.keys(copy.kinds)).toEqual([...REQUEST_KINDS]);
      expect(copy.sentNumber).toContain("{reference}");
      expect(copy.sentDeadline).toContain("{due}");
    }
  });
});
