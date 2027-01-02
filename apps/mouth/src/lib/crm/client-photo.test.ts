import { describe, expect, it } from "vitest";

import { clientPhoto } from "./client-photo";

describe("clientPhoto", () => {
  it.each([
    [
      "our storage: through the server, a new file is a new address",
      { avatar_url: "https://files.example.test/client-avatar/7/ab12cd34.jpg" },
      "/api/crm/clients/7/avatar?v=ab12cd34.jpg",
    ],
    [
      "elsewhere: as it is",
      { avatar_url: "https://drive.example.test/thumbnail?id=x" },
      "https://drive.example.test/thumbnail?id=x",
    ],
    [
      "kept as text in the record, left out by the list",
      { avatar_url: null, has_avatar: true },
      "/api/crm/clients/7/avatar",
    ],
    ["none", { avatar_url: null, has_avatar: false }, null],
    ["removed in the form", { avatar_url: "" }, null],
  ])("%s", (_, photo, expected) => {
    expect(clientPhoto({ id: 7, ...photo })).toBe(expected);
  });
});
