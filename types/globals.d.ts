// Globals the browser scripts share, for `tsc` (tsconfig.json). Not served: the site's files are in static/.

// `module` exists only when a script is loaded by Node (the tests); the scripts check for it first.
declare var module: { exports: unknown } | undefined;

/** Children for SM.el: nodes and text, nested in arrays or other lists; null, undefined, false and "" left out. */
type SMChild = Node | string | number | null | undefined | false | Iterable<SMChild>;

/** static/sm.js */
declare var SM: {
  el<K extends keyof HTMLElementTagNameMap>(tag: K, props?: Partial<HTMLElementTagNameMap[K]> & Record<string, any>, ...children: SMChild[]): HTMLElementTagNameMap[K];
  json(url: string): Promise<any>;
  fold(s: string): string;
  plural(n: number, forms: readonly string[]): string;
  fill(s: string, vars: Record<string, string | number>): string;
  count(n: number, forms: readonly string[]): string;
  clubLogo(club: string): HTMLImageElement | null;
  clubName(club: string, base: string, opts?: { label?: string, link?: boolean, frag?: string, className?: string }): HTMLElement;
};

/** templates/base.html: the English of a Polish string on an English page, else the string. */
declare function gettext(s: string): string;

/** static/captions.js: chapters and captions of the recordings */
declare var SM_CAPTIONS: typeof import("../static/captions.js");

/** static/links.js: the share links' form */
declare var SM_LINKS: {
  kompas: {
    HASH: RegExp;
    encode(len: number, ids: (string | number | null)[], answers: Record<string, string>, imp: Record<string, number>): string;
    decode(s: string, idsFor: (len: number) => (string | number | null)[] | null): { len: number, answers: Record<string, string>, imp: Record<string, number> } | null;
  };
  b64: { enc(obj: unknown): string; dec(s: string): any };
  tierlist: {
    encode(list: { title: string, sign?: string, theme?: string, tiers: [string, string, number[]][] }): string;
    decode(s: string): any;
  };
  predict: {
    HASH: RegExp;
    key(item: { sitting: number | string, root: number | string }): string;
    encode(codes: string[]): string;
    decode(txt: string, n: number): string[] | null;
  };
  compare: {
    parse(search: string): { a?: number[], b?: number[], fa: boolean | null, fb: boolean | null };
    query(pick: { a?: number[], b?: number[], fa: boolean | null, fb: boolean | null }): string;
  };
  player: {
    parse(search: string): { p: string | null, n: number | null, t: number | null };
    query(pick: { p: string | null, n: number | null, t: number | null }): string;
  };
  gdyby: {
    HASH: RegExp;
    encode(sitting: number | string, vote: number | string, codes: string[] | null): string;
    decode(hash: string, count: (sitting: number, vote: number) => number): { sitting: number, vote: number, codes: string[] | null } | null;
  };
};

/** static/amenddiff.js: the amendment viewer's views, as html text (also for Node) */
declare var SM_AMEND: typeof import("../static/amenddiff.js");

/** static/hall.js (SejmHall) and static/clubs.js (SM_CLUBS), read by the vote pages' scripts; not typed in full */
interface Window { SejmHall: any; SM_CLUBS: any; SM_VOICE: any; SejmomatPalette: any }

/** static/voice-words.js: what was said, understood; static/voice.js: speaking and listening */
declare var SM_WORDS: typeof import("../static/voice-words.js");
declare var SM_VOICE: any;
declare var SM_CLUBS: any;
