# Audyt eventów Sejmomatu

Stan kodu: 14 grudnia 2026, baza `f6ad421796782e8b556b6fd3a1fb195ab3555918`.
Zakres: `static/analytics.js`, `static/app.js`, `static/ai-request.js`, `static/kompas.js`,
`static/tierlist.js`, `games/sejmdle/sejmdle.js` i przygotowana konfiguracja GTM.
To audyt implementacji, nie potwierdzenie liczby zdarzeń w raportach GA4 ani ustawień konta GA4.

## Transport i triggery GTM

Wersja zastana wysyłała zdarzenia bezpośrednio przez `gtag` do `G-134T088FZ4`.
Migracja zachowuje 25 nazw własnych zdarzeń i istniejące warunki ich wywołania.

| Tag | Trigger GTM | Dane |
| --- | --- | --- |
| GA4 - Sejmomat - konfiguracja | Initialization – All Pages, raz na załadowanie | Stała `GA4 - Measurement ID` = `G-134T088FZ4`, `content_group` z `sm_content_group`, opcjonalny `debug_mode` |
| GA4 - Sejmomat - zdarzenia | Custom Event: dokładnie `sejmomat_event` | Nazwa GA4 z `sm_event_name`, parametry z `sm_event_params` |

Oba tagi wymagają `analytics_storage`. Sam kontener `GTM-K2WGG5LR` jest ładowany dopiero
po zgodzie. Własne eventy mają jeden wspólny trigger GTM; szczegółowe warunki biznesowe
pozostają w JavaScript i są opisane poniżej. `sejmomat_event` jest komunikatem transportowym,
nie dodatkowym eventem wysyłanym do GA4.

## Wspólne parametry i ograniczenia

- `content_group`: typ strony, np. `home`, `mp`, `club`, `vote`, `sitting`, `bill`, `print`,
  `amendment`, `committee`, `topic`, `veto`, `ai_summaries`, `szukaj`, `404`, `sejmdle_twarze`.
  Prefiks `/en/` jest pomijany. Pozostałe wartości pochodzą ze ścieżki.
- `debug_mode=true` tylko w trybie `?sm_debug=1`; tryb zostaje w danej karcie.
- GA dodaje własne dane, m.in. adres i tytuł strony, sesję i identyfikator klienta.
- `ui_label`: etykieta elementu, białe znaki zwinięte, cyfry zastąpione `#`, maksymalnie 60 znaków.
- `ui_region`: nagłówek, stopka, popup albo identyfikator/klasa sekcji; czasem pusty.
- Każdy event ponownie sprawdza aktualną zgodę. Limity na załadowanie strony: `ui_click` 60;
  `js_error`, `request_failed`, `resource_error`, `dead_click` po 5;
  `request_slow`, `rage_click` po 3; pozostałe nazwy po 20.

## Interakcje i treści — static/analytics.js

| Event GA4 | Parametry własne poza wspólnymi | Dokładny warunek wywołania |
| --- | --- | --- |
| `ui_click` | `ui_label`, `ui_kind`, `ui_region`; dla `summary`: `ui_action=open/close` | Kliknięcie przycisku, zakładki, rozwijanej sekcji lub obsługiwanego linku. Zwykłe linki w treści są pomijane, z wyjątkiem strony głównej; linki w header/footer/nav i kotwice są liczone. Osobne ścieżki share i wyników wyszukiwania kończą obsługę przed tym eventem. |
| `ui_change` | `ui_label`, `ui_value`, `ui_region` | `change` na select, checkbox albo radio. Select przekazuje tekst opcji, pozostałe `on/off`; tekst pól input nie jest tu wysyłany. |
| `share` | `method`, `content_type`, `item_id` | Kliknięcie przycisku/linku z etykietą pasującą do udostępniania, kopiowania lub pobierania; także linków w sekcji `.share` gry. To zamiar, bez potwierdzenia rezultatu. `method` jest etykietą przycisku, nie stałym słownikiem metod. |
| `content_copy` | `ui_region`, `length=short/medium/long` | Zdarzenie `copy` przy niepustym zaznaczeniu. Przedziały: poniżej 50, 50–499, co najmniej 500 znaków. Treść zaznaczenia nie jest wysyłana. |
| `scroll_depth` | `percent=25/50/75/100` | Przekroczenie progów dystansu możliwego do przewinięcia, z tolerancją 1 punktu. Każdy próg raz; tylko strony co najmniej 1,5 ekranu wysokości. |
| `search` | `search_term`, `results_count` | Na stronie `szukaj`: 2 sekundy po ostatniej obserwowanej zmianie wyników Pagefind; niepuste, inne niż poprzednio hasło. |
| `search_no_results` | `search_term` | Dodatkowo po `search`, gdy obliczona liczba wyników wynosi 0. |
| `search_result_click` | `search_term`, `position` | Kliknięcie linku w wyniku Pagefind; pozycja liczona od 1. Hasło pochodzi z ostatnio zarejestrowanego wyszukiwania. |
| `page_not_found` | `missing_path`, `from` | Inicjalizacja analityki na stronie z `.not-found`. Ścieżka do 100 znaków; referrer jako host i ścieżka, bez query. |

`search_term` jest obcinane do 60 znaków i zamieniane na małe litery. Obecność `@` lub
co najmniej 6 kolejnych cyfr zamienia całość na `[usunięte]`. Jest to częściowa filtracja;
nie obejmuje automatycznego adresu strony ani wszystkich możliwych danych osobowych.

## Błędy i wydajność — static/analytics.js

| Event GA4 | Parametry własne poza wspólnymi | Dokładny warunek wywołania |
| --- | --- | --- |
| `rage_click` | `ui_label`, `ui_region` | Trzeci kolejny klik w odległości poniżej 30 px na obu osiach; odstęp między kolejnymi klikami poniżej 1 sekundy. Cała sekwencja nie musi zmieścić się w 1 sekundzie. |
| `dead_click` | `ui_label`, `ui_kind`, `ui_region` | Klik w wybrane pozornie interaktywne elementy, m.in. zdjęcie, kartę, komórkę lub nagłówek, gdy kursor nie jest `pointer`; przez sekundę brak zmiany DOM i adresu. Zmiany nagłówka i bezskuteczne zmiany atrybutów są pomijane. |
| `js_error` | `error_message`, `error_source` | Nieobsłużony błąd skryptu z własnej domeny albo odrzucony Promise; pomija AbortError i część błędów obcych skryptów. Wiadomość do 100 znaków, źródło jako plik:linia albo `promise`. |
| `resource_error` | `request_host`, `page_type` | Błąd ładowania elementu IMG; tylko host zasobu, bez pełnego adresu obrazu. |
| `request_failed` | `request_host`, `request_path`, `status_code` | Przechwycony `fetch`: odpowiedź poza 2xx albo odrzucenie inne niż anulowanie. Dla błędu sieci status 0. Ścieżka bez query, cyfry zamieniane na `#`, limit 80 znaków. |
| `request_slow` | `request_host`, `request_path`, `duration_ms` | Udany `fetch` dłuższy niż 5 sekund. Nie obejmuje pobierania obrazów/skryptów ani XHR. |
| `page_perf` | `lcp_ms`, `cls_x1000`, `inp_ms`, `ttfb_ms`, `load_ms`, `perf_rating` | Pierwsze ukrycie dokumentu. Ocena `good/needs_improvement/poor` to najgorsza kategoria LCP, CLS i czasu interakcji. |

## Funkcje produktu

| Event GA4 | Parametry własne poza wspólnymi | Trigger w kodzie |
| --- | --- | --- |
| `ai_request` | `item_id` = numer druku | `static/ai-request.js`: po udanej odpowiedzi serwera na prośbę o streszczenie, nie po samym kliknięciu. |
| `kompas_account` | `ui_action=sign_in/save` | `static/kompas.js`: kliknięcie potwierdzenia po zaznaczeniu zgody na zapis Kompasu; przed logowaniem albo zapisem. Nie potwierdza sukcesu tych operacji. |
| `kompas_share` | `method=native_image/native_link/image_copy/image/link`, `length` | Po udanym natywnym share lub kopiowaniu obrazu; po uruchomieniu pobrania obrazu; dla linku także po nieudanym kopiowaniu, gdy ustawiany jest adres awaryjny. `length` to kod wariantu Kompasu `1/2/3/8/9` albo numer posiedzenia (zestaw z posiedzenia, 10 i więcej), nie liczba pytań. |
| `kompas_foe_word` | `ui_value=antyteza/arcywrog` | Zmiana sposobu nazywania przeciwieństwa w wyniku Kompasu. |
| `tierlist_export` | `placed`, `tiers`, `theme` | `static/tierlist.js`: po utworzeniu PNG i uruchomieniu pobrania. `placed` = liczba umieszczonych posłów, `tiers` = liczba rzędów. |
| `tierlist_share` | `placed` | Kliknięcie udostępnienia linku, po próbie kopiowania; rejestrowane również w ścieżce błędu. |
| `game_start` | `game`, `day_type=today/archive` | `games/sejmdle/sejmdle.js`: pierwszy zapis ruchu, gdy brak stanu gry na ten dzień. W Twarzach: po udanej odpowiedzi API start, każda runda. |
| `game_complete` | `game`, `day_type`, `result` | Wyświetlenie wyniku po ruchu w tej wizycie, jeśli gra nie jest jeszcze w zbiorze `finished`. `result` to tekst wyniku do 80 znaków, nie ustandaryzowane win/lose ani oddzielny wynik liczbowy. |
| `game_left_unfinished` | `game`, `day_type` | Dokument staje się ukryty, a gra ma ruch w tej wizycie i nie znajduje się w `finished`. Obejmuje przełączenie karty, nie tylko opuszczenie strony. |

## Zdarzenia automatyczne Google

`page_view` powstaje przy konfiguracji GA4 po zgodzie. W podglądzie po poprawce inicjalizacji
widoczna była jedna odsłona nowego załadowania oraz `ui_click` i `game_complete` z parametrami.
To nie jest potwierdzenie odbioru w panelu GA4.

Eksport GTM dopuszcza automatyczne wykrywanie poniższych interakcji. Ich faktyczne wysyłanie
zależy również od ustawień strumienia GA4, których nie potwierdzono w tym audycie.

| Event | Warunek | Parametry |
| --- | --- | --- |
| `page_view` | Wczytanie; opcjonalnie zmiana historii | `page_location`, `page_referrer` |
| `scroll` | Pierwsze osiągnięcie 90% | `engagement_time_msec` |
| `click` | Link zewnętrzny | `link_classes`, `link_domain`, `link_id`, `link_url`, `outbound` |
| `file_download` | Link do rozpoznawanego pliku | `file_extension`, `file_name`, `link_classes`, `link_id`, `link_text`, `link_url` |
| `form_start`, `form_submit` | Rozpoczęcie formularza, wysłanie | `form_id`, `form_name`, `form_destination`; submit: `form_submit_text` |
| `video_start`, `video_progress`, `video_complete` | Obsługiwany YouTube: start, progi, koniec | `video_current_time`, `video_duration`, `video_percent`, `video_provider`, `video_title`, `video_url`, `visible` |

Źródło definicji automatycznych:
[Google: Enhanced measurement events](https://support.google.com/analytics/answer/9216061?hl=en).
Google może również generować zdarzenia cyklu sesji, np. `session_start`, `first_visit`
i `user_engagement`; kod aplikacji ich sam nie wywołuje. `view_search_results`, jeżeli
włączone w GA4, wymaga osobnego sprawdzenia obok własnego `search`.

## Ustalenia i priorytety

1. **Błąd lejka gry.** `game_left_unfinished` dodaje grę do tego samego `finished`, którego
   używa `game_complete`. Po przełączeniu karty i powrocie ukończenie może nie zostać wysłane.
   Rozdzielić flagę zgłoszenia chwilowego opuszczenia od faktycznego ukończenia.
2. **Udostępnienie a zamiar.** Ogólny `share` mierzy kliknięcie; `tierlist_share` i część
   `kompas_share` występują także po błędzie. Nie traktować ich jako potwierdzonych udostępnień.
   Jedno działanie może wygenerować event ogólny i produktowy; nie sumować ich jako konwersji.
3. **Niepełny lejek Kompasu.** Brakuje jawnych eventów rozpoczęcia, postępu i ukończenia.
   `kompas_account` mierzy zamiar, nie sukces logowania/zapisu. Projektować pomiar bez
   przesyłania odpowiedzi politycznych ani wyników przypisanych konkretnej osobie.
4. **Niejednolity parametr `length`.** Kopiowanie treści używa kategorii tekstowej, a Kompas
   liczbowego kodu wariantu. Rozdzielić np. na `copy_length_bucket` i `quiz_variant`.
5. **Tekstowy wynik gry.** `result` zawiera różne formaty i opisy. Dodać stabilne pola,
   np. `outcome`, `score`, `attempts`, jeśli są adekwatne do danej gry.
6. **Przybliżona wydajność.** `cls_x1000` sumuje przesunięcia bez okien sesji, a `inp_ms`
   to największy zaobserwowany czas interakcji. Nie traktować ich jak oficjalnych Core Web Vitals.
   Brak obserwacji daje 0 i może skutkować pozornie dobrą oceną.
7. **Możliwe samoraportowanie błędów analityki.** Wrapper `fetch` nie odfiltrowuje hostów
   Google Analytics/GTM. Sprawdzić błędy z blokerów: mogą generować kolejne `request_failed`
   aż do limitu 5 zamiast opisywać awarię produktu.
8. **Wyszukiwarka i etykiety.** Szybki klik przed upływem 2 sekund może wysłać stare/puste
   `search_term`. Etykiety interfejsu różnią się językiem i treścią; stabilne identyfikatory
   działań ułatwią porównywanie raportów.
9. **Dane w parametrach.** Filtr słów wyszukiwania nie filtruje `page_location`, wiadomości
   błędów ani wszystkich etykiet. Sprawdzić przykładowe payloady pod kątem query i tekstu
   wprowadzanego przez czytelnika. Sam kod nie dowodzi wycieku danych.
10. **Ustawienia GA4 do sprawdzenia.** Rejestracja własnych wymiarów i metryk, key events,
    retencja, filtr debug/developer oraz Enhanced Measurement wymagają dostępu do GA4.
    Lista w `CLAUDE.md` nie obejmuje m.in. `placed`, `tiers`, `theme`; obecność pola w wysyłce
    nie dowodzi jego dostępności jako własnego wymiaru/metryki w raportach.

Migracja GTM nie naprawia automatycznie tych problemów biznesowych. Zmienia transport,
zachowując nazwy i wywołania; usuwa natomiast bezpośrednią konfigurację gtag z aplikacji
i poprawia zatrzymanie/wznowienie analityki po zmianie zgody.
