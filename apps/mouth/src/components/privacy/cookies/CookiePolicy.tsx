import type { Locale } from "@/i18n/types";
import { INK, inline, LegalPage, RULE } from "../LegalPage";
import { POLICIES } from "../policy";
import { COOKIE_TEXTS, COOKIES, cookiesPath } from "./texts";

export function CookiePolicy({ locale = "en" }: { locale?: Locale }) {
  const text = COOKIE_TEXTS[locale];
  return (
    <LegalPage
      locale={locale}
      eyebrow={POLICIES[locale].eyebrow}
      title={text.title}
      updated={POLICIES[locale].updated}
      path={cookiesPath}
    >
      <p className="text-lg pb-8">{text.lead}</p>
      <table className="w-full text-left text-sm">
        <thead>
          <tr style={{ ...INK, borderBottom: RULE }}>
            <th scope="col" className="py-2 pr-4 font-bold">
              Cookie
            </th>
            <th scope="col" className="py-2 font-bold">
              {text.purpose}
            </th>
          </tr>
        </thead>
        <tbody>
          {COOKIES.map(([name, kind]) => {
            const [lifetime, purpose] = text.about[name];
            return (
              <tr
                key={name}
                className="align-top"
                style={{ borderBottom: RULE }}
              >
                <th scope="row" className="py-2 pr-4 font-normal">
                  <span
                    className="font-mono text-xs break-words"
                    style={{ color: "var(--r19-copper)" }}
                  >
                    {name}
                  </span>
                  <span className="block">
                    {text.kinds[kind]} · {lifetime}
                  </span>
                </th>
                <td className="py-2">{purpose}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-sm py-8">{text.lifetime}</p>
      <section className="space-y-4 py-8" style={{ borderTop: RULE }}>
        <h2 className="text-xl font-bold tracking-tight" style={INK}>
          {text.managing}
        </h2>
        {text.paragraphs.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
        <p>{inline(text.questions)}</p>
      </section>
    </LegalPage>
  );
}
