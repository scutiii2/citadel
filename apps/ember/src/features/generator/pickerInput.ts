export const MAX_PICKER_ITEMS = 500;
export const MAX_PICKER_ROUNDS = 100;
export const MAX_PICKER_ITEM_LENGTH = 200;
export const MAX_PICKER_WEIGHT = 1000;

export function pickerLines(text: string): string[] {
  return text.split(/\r\n?|\n/).map(line => line.trim()).filter(Boolean);
}

/** Every nonblank CSV cell is an entry. Flatten line breaks for the line editor. */
export function pickerCsv(text: string): string[] {
  const source = text.replace(/^\uFEFF/, "");
  const cell = /(?:"((?:[^"]|"")*)"[ \t]*|([^",\r\n]*))(?:,|\r\n?|\n|$)/y;
  const entries: string[] = [];
  while (cell.lastIndex < source.length) {
    const match = cell.exec(source);
    if (!match) throw new Error("Invalid CSV. Check for missing or misplaced quotes.");
    const value = (match[1]?.replaceAll('""', '"') ?? match[2]).replace(/\r\n?|\n/g, " ").trim();
    if (!value) continue;
    if ([...value].length > MAX_PICKER_ITEM_LENGTH || entries.length === MAX_PICKER_ITEMS) {
      throw new Error(`CSV must contain at most ${MAX_PICKER_ITEMS} entries of up to ${MAX_PICKER_ITEM_LENGTH} characters each.`);
    }
    entries.push(value);
  }
  if (!entries.length) throw new Error("The CSV has no entries.");
  return entries;
}

// ISO 3166-1 alpha-2, including territories. ICU supplies the localized names.
const REGION_CODES = `AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP
KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ
NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW
SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ
UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW`;

export function pickerPreset(preset: "alphabet" | "countries"): string {
  if (preset === "alphabet") return [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"].join("\n");
  const names = new Intl.DisplayNames(["en"], { type: "region" });
  return REGION_CODES.split(/\s+/).map(code => names.of(code) ?? code).sort((a, b) => a.localeCompare(b, "en")).join("\n");
}
