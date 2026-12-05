import { describe, expect, it } from "vitest";
import { linkify } from "./linkify";

const links = (text: string) => linkify(text).filter((s) => s.href).map((s) => s.href);

describe("linkify", () => {
  it("links web addresses and emails and keeps the text", () => {
    const text = "see https://example.com/a?b=1, or (http://x.test/(y)) mail a.b@mail.co.";
    expect(links(text)).toEqual(["https://example.com/a?b=1", "http://x.test/(y)", "mailto:a.b@mail.co"]);
    expect(linkify(text).map((s) => s.text).join("")).toBe(text);
  });
  it("links nothing else", () => {
    expect(links("javascript:alert(1) data:text/html,x ftp://a.b <b>x</b> http://")).toEqual([]);
  });
});
