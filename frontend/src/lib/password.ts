/** Client-side hints only. The server enforces the real policy. */
export function passwordHints(pw: string, minLength = 12): string[] {
  const hints: string[] = [];
  if (pw.length < minLength) hints.push(`At least ${minLength} characters`);
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(pw)).length;
  if (classes < 3) hints.push("Mix three of: lowercase, uppercase, numbers, symbols");
  return hints;
}
