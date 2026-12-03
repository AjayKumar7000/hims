import { wordDiff } from "../lib/diff";
import { mergeAppend } from "../lib/merge";
import { passwordHints } from "../lib/password";

describe("mergeAppend", () => {
  it("adds new OCR text to local edits when the server only appended", () => {
    const base = "Fever for 3 days";
    const local = "Fever for 3 days, with chills";
    const server = "Fever for 3 days\n\n[OCR from a.jpg]\nCough";
    const r = mergeAppend(base, local, server);
    expect(r).toEqual({ kind: "merged", text: "Fever for 3 days, with chills\n\n[OCR from a.jpg]\nCough", added: "[OCR from a.jpg]\nCough" });
  });

  it("works when the section was empty", () => {
    const r = mergeAppend("", "", "[OCR]\nText");
    expect(r.kind === "merged" && r.text).toBe("[OCR]\nText");
  });

  it("reports a conflict when the server text was edited, not appended", () => {
    expect(mergeAppend("abc", "abcd", "xyz").kind).toBe("conflict");
  });
});

describe("wordDiff", () => {
  it("marks added and removed words", () => {
    const parts = wordDiff("pt has feevr", "pt has fever");
    expect(parts.filter((p) => p.type === "removed").map((p) => p.text.trim())).toContain("feevr");
    expect(parts.filter((p) => p.type === "added").map((p) => p.text.trim())).toContain("fever");
  });
});

describe("passwordHints", () => {
  it("accepts a strong password", () => {
    expect(passwordHints("Str0ng!Passw0rd")).toEqual([]);
  });
  it("flags short and simple passwords", () => {
    expect(passwordHints("abc").length).toBe(2);
  });
});
