import { render } from "@testing-library/react";
import { expect, it } from "vitest";

import Category from "./(blog)/[category]/loading";
import Contact from "./(blog)/contact/loading";
import News from "./(blog)/news/loading";
import Service from "./(blog)/services/[slug]/loading";
import Services from "./(blog)/services/loading";
import Team from "./(blog)/team/loading";
import Chapter from "./(book)/book/[chapter]/loading";
import Cell from "./(workspace)/admin/cell/loading";
import System from "./(workspace)/admin/system/loading";
import Activity from "./(workspace)/admin/team-activity/loading";
import ClientAnalytics from "./(workspace)/clients/analytics/loading";
import NewClient from "./(workspace)/clients/new/loading";
import IntelAnalytics from "./(workspace)/intelligence/analytics/loading";
import Composer from "./(workspace)/intelligence/article-composer/loading";
import NewsRoom from "./(workspace)/intelligence/news-room/loading";
import Oracle from "./(workspace)/intelligence/visa-oracle/loading";
import Report from "./(workspace)/lkpm/[id]/loading";
import SubmitReport from "./(workspace)/lkpm/submit/loading";
import Process from "./(workspace)/process/[id]/loading";
import NewProcess from "./(workspace)/process/new/loading";
import Appearance from "./(workspace)/settings/appearance/loading";
import Integrations from "./(workspace)/settings/integrations/loading";
import Profile from "./(workspace)/settings/profile/loading";
import Agents from "./agents/loading";
import Chat from "./chat/loading";
import Explorer from "./kbli-explorer/loading";
import Code from "./kbli/[code]/loading";
import KBLI from "./kbli/loading";
import Sector from "./kbli/sectors/[id]/loading";
import Sectors from "./kbli/sectors/loading";
import Portal from "./portal/(authenticated)/loading";
import Messages from "./portal/(authenticated)/messages/loading";
import Login from "./portal/login-upgraded/loading";
import Register from "./portal/register/loading";

it.each([
  [
    "cards",
    14,
    [Category, Contact, News, Service, Services, Team, Chapter, KBLI, Portal],
  ],
  [
    "filtered rows",
    28,
    [Cell, Activity, NewsRoom, Oracle, Agents, Sectors, Explorer],
  ],
  ["settings", 17, [System, Appearance, Integrations, Profile]],
  ["analytics", 15, [ClientAnalytics, IntelAnalytics]],
  ["form", 13, [NewClient, Composer, SubmitReport, NewProcess]],
  ["detail grid", 15, [Report, Process, Code, Sector]],
  ["chat", 10, [Chat, Messages]],
  ["portal form", 6, [Login, Register]],
] as const)(
  "routes loading %s render the same placeholders",
  (_, count, [First, ...others]) => {
    const { container, rerender } = render(<First />);
    expect(container.querySelectorAll(".skeleton")).toHaveLength(count);
    expect(container.textContent).toBe("");
    const markup = container.innerHTML;
    for (const Loading of others) {
      rerender(<Loading />);
      expect(container.innerHTML).toBe(markup);
    }
  },
);
