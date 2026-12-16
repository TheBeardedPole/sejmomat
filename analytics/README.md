# Analytics through GTM

- Container: `GTM-K2WGG5LR`, account **Sejmomat**, container **sejmomat.pl**.
- Existing GA4 destination: `G-134T088FZ4`; `GA_MEASUREMENT_ID` and the generated meta tag remain in use.
- [GTM workspace](https://tagmanager.google.com/#/container/accounts/6437737250/containers/327721973/workspaces/2).
- `gtm-container.json` is the importable configuration. This revision extends the version 2 export with the feature measurement plan.
- [Event inventory and audit](EVENTS.md).

## Runtime contract

`app.js` loads `analytics.js` after current-version optional consent. That script exposes
`sm_ga_id`, `sm_content_group` and optional `sm_debug` in `dataLayer` **before** consent
commands and the `gtm.js` event, then loads GTM. This ordering is required by the Initialization tag.
Sejmdle uses the same script and checks the current version of the stored consent.

The Google Analytics configuration tag fires once on **Initialization – All Pages**.
Both tags use the constant `GA4 - Measurement ID` (`G-134T088FZ4`): the native destination
tag requires a constant at publication. Keep it aligned with `GA_MEASUREMENT_ID` when changing properties.
The GA4 event tag fires on the custom event **`sejmomat_event`**, taking its name from
`sm_event_name` and parameters from `sm_event_params`. The previous payload is explicitly
cleared so unrelated parameters cannot leak between events. Application code calls `window.smTrack()` with event-specific fields. There is no separate direct `gtag('config')` or `gtag('event')` path.

The container itself is blocked before consent. After consent, `analytics_storage` is granted;
`ad_storage`, `ad_user_data` and `ad_personalization` stay denied. Both tags require
`analytics_storage`. Withdrawal sets `ga-disable-*`, updates consent and deletes GA cookies.
Re-granting uses the already loaded container. Storage events propagate changes between tabs;
if storage is blocked, the site's choice lasts for the current page only.

GTM disables Google Signals, ad personalisation and user-provided data collection. GA4 account
settings (including retention and registered custom definitions) require a separate check in GA4.

## Feature measurement

The event plan uses one shared namespace across features. The two sets in
`static/analytics.js` are the reporting contract. Register dimensions at event scope
and numeric fields as custom metrics. Use the same parameter name as the display name.
Use the built-in content group for the page family. The figure for people who used the
Compass is Total users for `kompas_first_answer`. For successful completions use
`kompas_complete`. `kompas_result_view` also covers shared and saved results.

`feature`, `item_type`, `mode`, `status`, `provider`, `entry_point`, `placement` and
`destination_type` are shared across events to conserve custom definition slots.
`action_id` replaces free-form element labels. `milestone` means percent except for
live media (seconds). `export_result` with status `initiated` confirms a download
action. Share intent and result are distinct. Legacy generic share and per-feature
share events are retired. Page URLs omit query and fragment, referrers retain the
origin only, and the container disables history-driven page views for local filters.
Avoid automatic site-search collection of raw terms. Video events cover native
HTML5 playback. YouTube embeds use enhanced measurement when supported.
Local `web-vitals` 5.1.0 is distributed under Apache 2.0 in `static/vendor`.

The historical [audit](EVENTS.md) describes the previous release. Always merge
the JSON in an empty workspace, resolve conflicts only for these tags/variables,
then check that unrelated settings have not changed. Before deploying, test for
one event tag per `sejmomat_event` and no carry-over after the null reset.

## Validation and release

Run the focused checks without installing dependencies:

```sh
node --test tests/analytics.test.js
node --check static/app.js
node --check static/analytics.js
git diff --check
```

Use GTM Preview against a page served with the modified scripts. Verify no Google script before
consent, successful configuration, one page view per load and event payloads with `?sm_debug=1`.
Then verify withdrawal and re-granting. In production, omit `sm_debug` and check a fresh browser
session, a returning consented session and a Sejmdle page. `debug_mode` is omitted outside debug.

Publish the tested GTM version before deploying the scripts. Changes are developed on a branch;
obtain the owner's approval before merging into `main` or starting a rebuild, as described in
`CLAUDE.md`. The static asset workflow deploys scripts; an approved rebuild refreshes script
version URLs in generated pages. Confirm the production page loads this GTM container once
and no longer loads the former direct integration. GTM itself may load a Google tag library;
that is expected and does not mean the old integration is still installed.

For rollback, revert the release commit and restore the preceding published GTM version
after the older script URLs have propagated. Preserve any unrelated changes made since release.
