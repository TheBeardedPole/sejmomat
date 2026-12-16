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
