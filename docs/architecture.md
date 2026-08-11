# Architektura

## Założenia

Projekt jest pojedynczym pakietem Python w układzie `src`. Domyślny generator
korzysta wyłącznie ze standardowej biblioteki i deterministycznych szablonów.
Opcjonalny generator OpenAI używa oficjalnego SDK i Responses API. Nie ma
agentów, routingu wielu modeli ani integracji z Instagramem.

Trend Research MVP jest równoległym, wcześniejszym przepływem. Przyjmuje ręcznie
dostarczone obserwacje i nie łączy się automatycznie z platformami.

`create-content` łączy istniejące przepływy bez warstwy agentowej, kolejki ani
plików pośrednich. Obiekty researchu i rekomendacji pozostają w pamięci do chwili
zapisania kompletnego pakietu kampanii.

`prepare-assets` jest kolejnym, niezależnym krokiem. Czyta zapisany i ponownie
zwalidowany `video_plan.json`, ale nie uruchamia researchu, generatora treści ani
LLM.

`build-render-plan` łączy wyłącznie zapisane `video_plan.json` i
`asset_manifest.json`. Jest deterministyczną granicą przed rendererem; nie
pobiera materiałów i nie zmienia metadanych kampanii.

`render-video` jest lokalnym wykonawcą tego kontraktu. Korzysta wyłącznie ze
standardowej biblioteki Pythona oraz systemowych programów FFmpeg/ffprobe, bez
nowej integracji sieciowej.

## Przepływ danych

```text
brief JSON
    ↓
wczytanie i walidacja
    ↓
ContentBrief
    ↓
wybór: template | openai
    ↓
szablony lub zweryfikowany JSON z OpenAI
    ↓
wspólna finalizacja captionu
    ↓
ContentPackage
    ↓
data/output/<content_id>/
```

```text
research JSON z ręcznymi sygnałami
    ↓
ścisła walidacja i stabilne signal_id
    ↓
wybór: template | openai Structured Outputs
    ↓
5 kandydatów z surowymi składowymi ocen
    ↓
lokalne total_score i deterministyczny ranking
    ↓
ResearchResult
    ↓
data/output/<research_id>/research.json
```

```text
research input + brief input
    ↓
walidacja obu kontraktów i ich zgodności
    ↓
ResearchResult → SelectedResearchIdea
    ↓                    (bez zapisu pośredniego)
generator treści template | openai
    ↓
lokalna walidacja VideoPlan i budowa full_voiceover
    ↓
CampaignPackage
    ↓
atomowy zapis 6 plików do data/output/<campaign_id>/
```

```text
video_plan.json + metadata.json
    ↓
ponowna walidacja kontraktu kampanii
    ↓
fixture | Pexels stock | lokalne zdjęcia produktu | descriptor tekstu
    ↓
lokalny scoring i deterministyczny wybór
    ↓
walidacja pliku, SHA-256 i relatywne ścieżki
    ↓
AssetManifest + ATTRIBUTION + podsumowanie metadata
    ↓
atomowa podmiana całego katalogu kampanii
```

```text
video_plan.json + asset_manifest.json + lokalne pliki assets
    ↓
ścisła walidacja scen, formatu, ścieżek, rozmiaru i SHA-256
    ↓
deterministyczne fit_mode, trim_mode i render_notes
    ↓
RenderPlan 1.0
    ↓
atomowy zapis campaign-dir/render_plan.json
```

```text
render_plan.json + pliki source_path
    ↓
pełna walidacja planu, ścieżek, SHA-256 i źródeł przez ffprobe
    ↓
normalizacja każdej sceny do H.264 1080 × 1920, 30 fps, yuv420p, bez audio
    ↓
tekst z pliku UTF-8 + cut lub deterministyczny xfade
    ↓
walidacja finalnego MP4 przez ffprobe + SHA-256
    ↓
atomowa publikacja render/ i aktualizacja metadata.json
```

## Komponenty

- `models.py` definiuje jawne dataclasses briefu, treści, researchu oraz
  `VideoPlan`, `VideoScene` i manifestu assetów.
- `asset_provider.py` realizuje jawny scoring, lokalne obrazy, fixture oraz
  ograniczony klient HTTP Pexels bez ogólnego downloadera URL.
- `asset_validation.py` niezależnie egzekwuje ścisły kontrakt manifestu, enumy,
  podsumowanie i bezpieczeństwo ścieżek.
- `asset_pipeline.py` materializuje sceny i atomowo rozszerza kampanię.
- `asset_errors.py` definiuje bezpieczne błędy domenowe granicy CLI.
- `render_validation.py` niezależnie egzekwuje zamknięty kontrakt `RenderPlan`
  1.0, ciągły timing, enumy oraz zgodność podsumowania.
- `render_plan.py` łączy sceny, sprawdza integralność lokalnych źródeł i zapisuje
  pojedynczy pochodny artefakt atomowo.
- `render_errors.py` definiuje kontrolowane błędy kontraktu i integralności.
- `ffmpeg_renderer.py` wykonuje preflight, bezpieczne procesy, normalizację scen,
  składanie timeline'u, probing oraz atomową publikację filmu.
- `renderer_validation.py` egzekwuje zamknięty kontrakt `RenderReport` 1.0.
- `renderer_errors.py` definiuje kontrolowane błędy systemowych narzędzi,
  wejścia, renderowania, walidacji i overwrite.
- `campaign.py` sprawdza zgodność wejść, tworzy stabilny `campaign_id`, wybiera
  `SelectedResearchIdea` i składa audytowalne metadane kampanii.
- `validation.py` wczytuje JSON i egzekwuje kontrakt briefu.
- `research_validation.py` waliduje wejście researchu, surowych kandydatów i
  końcowy kontrakt rankingu.
- `research_scoring.py` stosuje jawne wagi, liczy `total_score` i rozstrzyga
  remisy.
- `research_generator.py` tworzy pięć deterministycznych pomysłów albo deleguje
  jedno wywołanie do generatora OpenAI, a następnie nadaje ID i rekomendację.
- `openai_research_generator.py` definiuje osobny prompt researchu, ścisły JSON
  Schema i mapowanie odpowiedzi bez przejmowania obliczeń aplikacji.
- `generator.py` tworzy bezpieczny `content_id`, obsługuje generator szablonowy,
  współdzieloną sanitizację i finalizację captionu oraz prosty wybór `template`
  albo `openai`.
- `openai_generator.py` buduje dane bez URL afiliacyjnego, wywołuje jeden model,
  waliduje odpowiedź JSON i mapuje ją do `ContentPackage`; dla `create-content`
  to samo wywołanie Structured Outputs zwraca także surowy plan scen.
- `video_plan.py` zawiera wspólną lokalną walidację planu oraz deterministyczny
  plan template 5 × 4 sekundy.
- `storage.py` zapisuje cztery pliki treści, pojedynczy `research.json` albo sześć
  plików kampanii oraz chroni istniejący katalog przed nadpisaniem.
- `pipeline.py` obsługuje samodzielne przepływy i połączony pipeline w pamięci.
- `main.py` udostępnia komendy `generate`, `research`, `create-content`,
  `prepare-assets`, `build-render-plan` i `render-video` oraz
  obsługuje znane błędy na granicy aplikacji.
- `tests` weryfikuje kontrakt wejścia, wynik na dysku, metadane, ochronę przed
  nadpisaniem i CLI.

## Kontrakty i bezpieczeństwo

Brief musi być obiektem JSON zawierającym dokładnie osiem wymaganych,
niepustych pól tekstowych. `affiliate_url` musi być adresem HTTP lub HTTPS.
Nieznane pola są odrzucane.

Identyfikator treści składa się ze znormalizowanej nazwy produktu oraz skrótu
SHA-256 deterministycznej reprezentacji briefu. Zawiera tylko małe litery,
cyfry i łączniki, więc nie może wyjść poza katalog wynikowy.

Istniejący pakiet nie jest nadpisywany bez jawnego `--overwrite`. URL
afiliacyjny trafia wyłącznie do `caption.md` i `metadata.json`. CLI wypisuje
jedynie ścieżkę wyniku albo bezpieczny komunikat błędu — nie loguje briefu.

Oba generatory przekazują treść captionu do jednej deterministycznej funkcji.
Usuwa ona zwrócone lub wpisane wcześniej duplikaty, a następnie dodaje na
początku `REKLAMA | Link afiliacyjny` i na końcu jeden `affiliate_url`. Model
OpenAI nie odpowiada za oznaczenie i nie otrzymuje ani jego tekstu, ani URL.

Generator OpenAI nie otrzymuje `affiliate_url`. SDK odczytuje
`OPENAI_API_KEY` ze środowiska, a aplikacja nie zapisuje ani nie loguje klucza.
Odpowiedź jest wymuszana schematem JSON z polami `idea`, `script` i `caption`,
a w `create-content` także `video_plan`, po czym jest ponownie walidowana
lokalnie. Surowa odpowiedź API nie jest zapisywana. Prompt 4.0 wymaga polskiej
treści, określonej struktury krótkiej rolki, produkowalnego faceless planu oraz
reguł jakości i compliance. Metadane zapisują stałe `prompt_version` i `model`
oraz pełny brief, ale nie pełny prompt.

Błędy braku klucza, pakietu SDK, API lub kontraktu odpowiedzi są zamieniane na
kontrolowany błąd aplikacji i prezentowane przez CLI bez tracebacka.

## Pipeline kampanii

Oba wejścia są najpierw niezależnie walidowane. Następnie aplikacja wymaga
literalnej zgodności pól `product_name`, `product_description`, `niche`,
`audience` i `audience_problem` po usunięciu zewnętrznych spacji. Niespójność
kończy przepływ przed uruchomieniem generatorów i przed utworzeniem katalogu.

Research powstaje raz i nie jest serializowany pomiędzy etapami. Z jego jednej
rekomendacji aplikacja tworzy `SelectedResearchIdea` zawierający identyfikatory,
concept, hook, content angle, rationale, sygnały wspierające i heurystyczny wynik.
Oba generatory treści przyjmują ten sam opcjonalny model. Template wykorzystuje
go deterministycznie, a Prompt 4.0 instruuje OpenAI, aby rozwijał wybrany koncept
i nie ujawniał odbiorcy scoringu ani danych technicznych.

`campaign_id` jest skrótem SHA-256 deterministycznej reprezentacji briefu i
research inputu. Wybór generatorów nie zmienia tożsamości wejścia. Writer tworzy
wszystkie pliki w katalogu tymczasowym. Nowy katalog kampanii pojawia się dopiero
po przygotowaniu kompletu, a przy `--overwrite` poprzedni poprawny katalog jest
zachowany jako kopia do chwili skutecznego podstawienia nowej wersji.

Adres afiliacyjny i dokładne oznaczenie reklamowe są usuwane z danych kierowanych
do obu modeli. Oryginalne, zwalidowane wejścia nie są modyfikowane. Pełny research
jest zapisywany z tego samego obiektu, który wskazał rekomendację przekazaną do
generatora treści.

## Plan produkcji wideo

Plan jest częścią `ContentPackage` tylko w połączonym pipeline. Samodzielne
`generate` pozostaje kompatybilne i nadal zapisuje cztery dotychczasowe pliki.
`create-content` wymaga planu przed zbudowaniem `CampaignPackage` i zapisuje
`video_plan.json` razem z pozostałymi pięcioma artefaktami.

Model zwraca sceny, parametry formatu i notatki, ale nie zwraca niezależnego
`full_voiceover`. Aplikacja buduje go deterministycznie, łącząc voiceovery scen
pojedynczą spacją. Lokalna walidacja egzekwuje dokładny format 1080 × 1920,
proporcje 9:16, język polski, 15–30 sekund, 4–7 scen oraz ciągłą oś czasu.
Voiceover ma limit 3 słów na sekundę, tekst ekranowy 80 znaków i 12 słów, a
zapytanie assetu 120 znaków bez URL-i, hashtagów i CTA.

Plan dopuszcza `stock_video`, `product_image`, `screen_recording`,
`generated_image` i `text_animation`, lecz sam generator planu niczego nie
pobiera ani nie renderuje. Sceny mają być wykonalne bez twarzy autora i zawsze
mają `safe_zone=true`. Renderer 1.0 mapuje flagę na stałe marginesy 200 px od
góry i 330 px od dołu; MVP nie ma osobnych profili Instagram/TikTok.

Walidator przeszukuje wszystkie teksty pod kątem zarządzanego URL-a i dokładnego
oznaczenia afiliacyjnego. Odrzuca też pełne URL-e w treści scen, wewnętrzne
identyfikatory i scoring w tekście dla odbiorcy. Metadane kampanii przechowują
tylko format, proporcje, czas, liczbę scen, język i rozdzielczość — bez scen,
voiceoveru, zapytań assetów, promptu czy surowej odpowiedzi API.

Plan OpenAI jest częścią jednego wywołania content generatora. Dzięki temu nie ma
drugiego kosztu ani ryzyka rozjazdu między osobnymi odpowiedziami. Template nie
ma `content_prompt_version`, bo nadal nie używa promptu; zachowuje istniejące
`template_version`. Wszystkie elementy są gotowe i zwalidowane przed rozpoczęciem
atomowego zapisu, więc błędny plan nie tworzy częściowego pakietu i nie zastępuje
poprzedniego wyniku.

## Asset pipeline

Manifest w wersji `1.0` rozdziela plan produkcyjny od konkretnych plików.
`stock_video` może użyć fixture albo Pexels, `product_image` nigdy nie jest
wyszukiwany w stockach i pochodzi wyłącznie z jawnego lokalnego katalogu, a
`text_animation` tworzy tylko descriptor dla renderera. `generated_image` oraz
`screen_recording` pozostają `deferred`. Tryb `--require-all-assets` zamienia
każdy `deferred`, `missing` lub `failed` w błąd przed zapisem.

Scoring stocku ma sześć jawnych składowych: orientacja 30, rozdzielczość 25,
czas 20, kolejność wyniku API jako ograniczony sygnał 10, rozsądny wariant pliku
10 i kompletność metadanych 5. Kolejność API nie jest przedstawiana jako
semantyczna wiedza. Remisy rozstrzygają kolejno wynik, orientacja pionowa,
odległość od 1080 × 1920, mniejsza rozdzielczość i `provider_asset_id`.

W obrębie jednego uruchomienia pipeline przechowuje lokalny zbiór identyfikatorów
stocków Pexels wybranych dla wcześniejszych scen. Gdy najlepszy kandydat był już
użyty, wybierany jest najwyżej oceniony nieużyty kandydat tylko wtedy, gdy traci
maksymalnie 10 punktów (`MAX_DIVERSITY_SCORE_DROP`). W przeciwnym razie najlepszy
asset może zostać użyty ponownie. Reguła jest deterministyczna i nie dotyczy
zdjęć produktu, descriptorów tekstowych ani strategii odroczonych.

Klient Pexels wysyła klucz tylko w nagłówku `Authorization` do stałego endpointu
`https://api.pexels.com/v1/videos/search`. Parametry są ograniczone do pionowego
Full HD, polskiego locale, strony 1 i 1–20 wyników. Download URL musi mieć HTTPS,
rozszerzenie `.mp4` oraz host z zamkniętej allowlisty Pexels/Vimeo. Redirecty są
wyłączone, TLS pozostaje włączony, a localhost, prywatne IP, `file://`, `data://`
i dowolne hosty użytkownika są odrzucane. Pobieranie strumieniowe ma timeout,
limit dwóch retry, maksymalny rozmiar 25 MB, wymagany `video/mp4`, plik tymczasowy
i hash SHA-256.

Lokalne zdjęcia produktu są enumerowane tylko bezpośrednio we wskazanym katalogu.
Symlinki wychodzące poza katalog, nieznane rozszerzenia, puste pliki i pliki ponad
25 MB są pomijane. Bez Pillow wymiary pozostają `null`; wybór preferuje zgodność
nazwy z produktem, a potem stabilną nazwę pliku.

Writer kopiuje dotychczasową kampanię do katalogu tymczasowego, przygotowuje tam
wszystkie pliki, manifest, attribution i metadata, a następnie podmienia cały
katalog kampanii. Dzięki temu pozostałe artefakty zachowują dokładną zawartość,
a błąd lub nieudany overwrite nie usuwa poprzedniego pakietu.

`ATTRIBUTION.md` zapisuje autora i źródło Pexels także wtedy, gdy uznanie nie jest
wymagane przez licencję. Nie zawiera download URL ani nagłówków. Stock nie może
sugerować, że przedstawiona osoba używa lub poleca produkt albo osiągnęła
reklamowany wynik; ta zasada wymaga również kontroli człowieka.

## Renderer plan

`RenderPlan` w wersji `1.0` jest pochodnym, zamkniętym kontraktem 1080 × 1920,
9:16 i 30 fps. Sceny są łączone wyłącznie po `scene_number`; ich liczba,
kolejność, strategia, format i `campaign_id` muszą być zgodne. Timing pochodzi bez
zmian z `video_plan.json`: zaczyna się od zera, jest ciągły, a ostatnie
`end_seconds` i suma scen równają się całkowitemu czasowi planu.

Dla źródła `video` builder ustawia `cover` oraz `trim` albo `loop` na podstawie
oryginalnego czasu pliku. Obraz otrzymuje `contain/hold`, descriptor tekstu
`contain/generated`, a brak materiału `contain/none` i `not_renderable`. Są to
wyłącznie instrukcje; pliki nie są fizycznie kadrowane, przycinane ani zapętlane.

Każdy asset `ready` musi istnieć, być niepustym zwykłym plikiem wewnątrz katalogu
kampanii oraz zgadzać się z rozmiarem i SHA-256 manifestu. Ścieżki absolutne,
traversal i symlinki wychodzące poza kampanię są odrzucane. Domyślny
`--require-all-assets` odrzuca każdą scenę `not_renderable`; wariant
`--no-require-all-assets` zachowuje ją jawnie w planie. Zapis tymczasowy i
atomowa podmiana chronią poprzedni plan podczas `--overwrite`.

Builder nie zmienia `metadata.json`, `video_plan.json`, `asset_manifest.json` ani
`assets/`. `render_plan.json` jest ostatnim kontraktem przed FFmpeg, ale nadal
wymaga kontroli człowieka i nie jest materiałem wideo.

## FFmpeg Renderer 1.0

Renderer wymaga kompletnego planu z `all_scenes_renderable=true`. Przed pracą
odnajduje `ffmpeg` i `ffprobe` przez `PATH`, odczytuje ich wersje i sprawdza
encoder H.264 oraz stały zestaw filtrów. Każdy subprocess otrzymuje listę
argumentów, `shell=False` i jawny timeout. JSON nie może dostarczać programu,
kodeka, filtra ani dodatkowych argumentów.

Źródła video/image są sprawdzane przez `ffprobe`, niezależnie od rozszerzenia.
Wideo przechodzi proporcjonalne skalowanie `cover`, centralny crop oraz `trim` lub
ograniczony czasem `loop`. Obraz używa `contain`, czarnego `pad` i `hold`.
Descriptor ma dokładnie zamknięty kontrakt i jest mapowany na stały generator
czarnego tła; nie jest wykonywany. Wszystkie sceny są kodowane od timestampu zero
do H.264, 1080 × 1920, 30 fps, SAR 1:1 i `yuv420p`, bez audio.

Tekst jest normalizowany i zawijany w Pythonie, zapisywany do tymczasowego pliku
UTF-8, a `drawtext` korzysta z `textfile`. Dane użytkownika nie są interpolowane
jako filtr. Resolver akceptuje wskazany lokalny `.ttf`/`.otf` albo szuka krótkiej
listy fontów systemowych; raport przechowuje wyłącznie `system` lub `user`.

`cut` używa concat. `fade`, `zoom` i `slide` mapują się odpowiednio na `fade`,
`zoomin` i `slideleft` filtra xfade. Poprzednia scena otrzymuje deterministyczny
tail 0,30 s, dlatego overlap nie zmienia nominalnych granic ani finalnego czasu.
Finalne kodowanie preferuje `libx264`, preset `fast`, CRF 22 i `+faststart`.

Po renderze `ffprobe` wymaga dokładnie jednego strumienia H.264 1080 × 1920,
`yuv420p`, około 30 fps, bez audio i czasu w tolerancji 0,10 s. Dopiero wtedy
powstaje SHA-256 i ścisły `render_report.json`. Katalog roboczy
`.render-tmp-<id>` pozostaje prywatny do końca operacji. Przy `--overwrite`
poprzedni `render/` i `metadata.json` mają kopie rollback aż do udanej publikacji;
błąd zachowuje poprzednie artefakty. Raport nie zapisuje ścieżek absolutnych,
poleceń, stderr, font path ani środowiska.

## Research i ranking

Wejście researchu wymaga co najmniej jednej platformy i jednego sygnału. Dozwolone
platformy to Instagram i TikTok, a źródła sygnałów są ograniczone do wartości
kontraktu. `signal_id`, `research_id` i `idea_id` są stabilnymi skrótami SHA-256
deterministycznej reprezentacji danych i są bezpieczne dla systemu plików.

Generator szablonowy korzysta bezpośrednio z dostarczonych sygnałów. Generator
OpenAI otrzymuje pełne ręczne obserwacje i ich ID, ale schema nie dopuszcza
`total_score` ani pola rekomendacji. Lokalna walidacja odrzuca dodatkowe pola,
nieznane sygnały, niepoprawne typy, zakresy i kąty treści. Rationale musi osobno
oznaczyć „Obserwacja z danych” oraz „Wniosek modelu”. Prompt zabrania wymyślania
dowodów trendu i wymaga obniżenia `compliance_safety` przy ryzykownych obietnicach.

Jawne wagi są decyzją aplikacji i sumują się bez normalizacji do dokładnie 100%:
`trend_fit` 20%, `product_fit` 25%, `hook_strength` 15%, `production_ease` 10%,
platform fit łącznie 15% oraz `compliance_safety` 15%. Przy jednej platformie jej
pole otrzymuje pełne 15%, a drugie 0%. Przy Instagramie i TikToku oba pola mają
po 7,5%. Taki kontrakt usuwa niejednoznaczność wcześniejszych wag nominalnych i
pozwala bezpośrednio audytować obliczenie. Wynik jest zaokrąglany do liczby
całkowitej. Remisy rozstrzygają kolejno `product_fit`, `compliance_safety` i
rosnące `idea_id`.

Research jest heurystyką do ręcznej oceny, nie predykcją viralu. W tej wersji
sygnały są wyłącznie ręczne. Instagram, TikTok i Google Trends mogą stać się
przyszłymi źródłami, ale nie ma obecnie automatycznego pobierania ani scrapingu.

## Ograniczenia MVP

Nie ma publikacji ani trwałego rejestru poza plikami. Generator
OpenAI ma jeden model, jeden prompt, brak retry, streamingu i konfiguracji
providerów. Compliance obejmuje obecnie wyłącznie rynek polski i nie jest osobnym
silnikiem prawnym. Pakiety są materiałem do ręcznej weryfikacji i dalszej obróbki.
Research nie publikuje treści, nie renderuje wideo i nie potwierdza realności
ręcznie wpisanych danych; zachowuje je jedynie jako audytowalny kontekst wyniku.
Nie ma automatycznego pobierania trendów, publikacji ani analityki kampanii.
`asset_search_query` jest wyłącznie opisem przyszłego materiału. Brak pobierania
stocków, generowania obrazów i klipów, screen recordingu, TTS oraz plików audio.
Plan i treści wymagają ręcznej kontroli przed produkcją i publikacją.
Asset pipeline sam nie renderuje `reel.mp4`, nie wykonuje TTS, nie generuje
obrazów i nie nagrywa ekranu. Osobny Renderer 1.0 tworzy wyłącznie niemy film
z istniejących assetów i tekstu ekranowego. Nie ma audio, TTS, muzyki, MoviePy,
generowania napisów, pobierania nowych assetów ani publikacji. FFmpeg/ffprobe są
lokalnym wymaganiem systemowym i nie są instalowane ani bundlowane przez projekt.
