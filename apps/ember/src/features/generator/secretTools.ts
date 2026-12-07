/** The generators that make a secret or a code, their options and how a value is written on screen. */
export type SecretTool = "password" | "passphrase" | "pin" | "totp-secret" | "totp";

export interface SecretResult {
  value: string;
  bits: number | null;
  /** Seconds a TOTP code stays valid. */
  remaining: number | null;
}

export const isSecretTool = (id: string | undefined): id is SecretTool =>
  id === "password" || id === "passphrase" || id === "pin" || id === "totp-secret" || id === "totp";

export const isDigitTool = (tool: SecretTool): boolean => tool === "pin" || tool === "totp";

export function defaultSecretOptions() {
  return {
    password: { length: 20, use_upper: true, use_lower: true, use_digits: true, use_symbols: true, exclude_ambiguous: false },
    passphrase: { words: 6, separator: "-", capitalize: false, add_number: false },
    pin: { length: 6 },
    totpSecret: { issuer: "", account: "" },
    totp: { secret: "", digits: 6, period: 30 },
  };
}
export type SecretOptionValues = ReturnType<typeof defaultSecretOptions>;

/** The one number a tool is sized by, or undefined for the tools without one. */
export function sizingFor(tool: SecretTool, options: SecretOptionValues) {
  if (tool === "password") return { label: "Length", min: 8, max: 128, presets: [12, 16, 20, 32, 64], value: options.password.length, set: (n: number) => { options.password.length = n; } };
  if (tool === "passphrase") return { label: "Words", min: 3, max: 12, presets: [4, 5, 6, 8, 10], value: options.passphrase.words, set: (n: number) => { options.passphrase.words = n; } };
  if (tool === "pin") return { label: "Digits", min: 4, max: 12, presets: [4, 6, 8, 10, 12], value: options.pin.length, set: (n: number) => { options.pin.length = n; } };
  return undefined;
}

/** Hidden values are dots; setup keys read in fours and one-time codes in threes. */
export function shownValue(tool: SecretTool, value: string, revealed: boolean): string {
  const text = revealed ? value : "•".repeat(Math.min(value.length, 32));
  if (tool === "totp-secret") return text.replace(/(.{4})(?=.)/g, "$1 ");
  return tool === "totp" && revealed ? text.replace(/(\d{3})(?=\d)/g, "$1 ") : text;
}

export function alphabetFor(tool: SecretTool): string {
  if (isDigitTool(tool)) return "0123456789";
  if (tool === "totp-secret") return "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  return "ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789!#$%&*?@";
}

export interface Strength {
  word: "Weak" | "Fair" | "Strong" | "Very strong";
  tone: "weak" | "fair" | "good" | "best";
  /** Filled bars, 1 to 4. */
  level: 1 | 2 | 3 | 4;
}

const STRENGTHS: readonly Strength[] = [
  { word: "Weak", tone: "weak", level: 1 },
  { word: "Fair", tone: "fair", level: 2 },
  { word: "Strong", tone: "good", level: 3 },
  { word: "Very strong", tone: "best", level: 4 },
];

/** A PIN sits behind a lockout, so it is judged against other PINs: by digits, not by password bits. */
export function strengthOf(tool: SecretTool, value: string, bits: number): Strength {
  const [score, steps] = tool === "pin" ? [value.length, [6, 8, 10]] : [bits, [50, 80, 112]];
  return STRENGTHS[steps.filter(step => score >= step).length]!;
}

/** A press on a value box counts, unless it lands on a control or on the value itself. */
export const isBoxPress = (event: Event): boolean => !(event.target as Element).closest("button, [data-testid=generated-value]");
