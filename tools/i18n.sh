#!/bin/sh
# Brings the English catalog (locale/en/LC_MESSAGES/messages.po) up to date with the strings the templates and
# Python modules pass to _() or mark with N_() (babel.cfg), then lists what still needs English.
#   New strings come in with an empty msgstr; a string whose Polish changed comes in marked "fuzzy" with the
#   old English as a suggestion (shown in Polish until someone checks it and removes the flag); strings no
#   longer used move to the end as obsolete (#~), where they can be deleted.
# Run from anywhere with the project's virtualenv active (needs Babel, requirements.txt).
set -e
cd "$(dirname "$0")/.."
pot=$(mktemp -t sejmomat-messages.XXXXXX)
trap 'rm -f "$pot"' EXIT
pybabel -q extract -F babel.cfg -k N_ --no-wrap --sort-by-file --add-location=file \
  --project=Sejmomat --copyright-holder=Sejmomat -o "$pot" .
pybabel -q update -i "$pot" -d locale -D messages -l en --no-wrap --previous --ignore-pot-creation-date
python -m sejmomat.i18n
