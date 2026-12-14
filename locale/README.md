# Translations

Sejmomat is written in Polish; the English edition (`/en/`) comes from a gettext catalog,
`en/LC_MESSAGES/messages.po`. Each entry's `msgid` is the Polish text exactly as the code has it,
its `msgstr` the English. The Polish pages need no catalog.

## Where strings come from

- Templates: `{{ _("Posłowie") }}`.
- Python: a label defined in a table or constant and shown later through `_()` is marked where it is
  defined, `N_("Komisja stała")` (`sejmomat/i18n.py`; also a template global). `N_` changes nothing: it
  only lets the extraction find the string. Write each phrase whole: `_("Komisja " ~ kind)` cannot be
  found or translated.
- Browser scripts (`static/*.js`): `gettext("Zgadzam się")`, the Polish written whole, as in
  templates (no `+` of variables, no template literals; a placeholder such as `{n}` is replaced after).
  `templates/base.html` gives every page `window.gettext` and, on English pages, the English of these
  strings only (`i18n.script_catalog`: entries used in `static/`, about 3 KB). Labels a page script
  gets from its template (`data-labels`) stay there: they are translated in the template.
- Not here (Polish only by design): Sejmdle, the images to share, social media posts, the stream's
  overlays, Neon's boot screen.

## Updating the catalog

With the project's virtualenv active (Babel is in `requirements.txt`):

    tools/i18n.sh

It extracts every string (`babel.cfg`), updates the catalog and lists what needs English:

- **New** strings come in with an empty `msgstr`. Write the English.
- **Changed** Polish comes in as `#, fuzzy`, with the old English as a suggestion and the old Polish
  in `#|` lines. Fuzzy entries are not used (the page shows Polish) until you check the English and
  delete the `#, fuzzy` line and the `#|` lines.
- **Unused** strings move to the end as obsolete (`#~`). Delete them when you are sure. When a string
  comes back, Babel does not restore it from there: it arrives as new or fuzzy.

The build also lists anything shown in Polish on an English page (`[en] untranslated strings`), and
`tests/test_i18n.py` fails until every extracted string has English.

`.po` files open in any translation editor (Poedit, Weblate, Lokalize); keep the `msgid` lines as
they are.
