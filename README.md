# Instagram AI Factory

Instagram AI Factory to rozwijany etapami system wspierający tworzenie treści
afiliacyjnych na Instagramie. Pierwszy cel biznesowy projektu to osiągnięcie
100 zł prowizji afiliacyjnej.

## Obecny zakres MVP

Na tym etapie projekt zapewnia pierwszy działający przepływ produktu:

- pakiet Python w układzie `src`,
- walidację briefu afiliacyjnego zapisanego jako JSON,
- domyślne, deterministyczne tworzenie treści z prostych szablonów,
- opcjonalne tworzenie treści przez OpenAI z ustrukturyzowaną odpowiedzią,
- osobny etap researchu z ręcznie dostarczonych sygnałów trendów,
- pięć pomysłów ocenianych i porządkowanych deterministycznie,
- połączony pipeline przekazujący rekomendację researchu do generatora treści,
- walidowany plan produkcji pionowego filmu dla połączonego pipeline'u,
- materializację assetów scen z fixture, Pexels lub lokalnych zdjęć produktu,
- deterministyczny `render_plan.json` łączący plan scen z gotowymi assetami,
- lokalny Renderer 1.0 tworzący i walidujący rzeczywisty pionowy `reel.mp4`,
- deterministyczne oznaczenie polskiej treści afiliacyjnej w każdym captionie,
- zapis `idea.md`, `script.md`, `caption.md` i `metadata.json`,
- ochronę istniejących pakietów przed niejawnym nadpisaniem,
- CLI uruchamiające cały przepływ,
- testy automatyczne,
- konfigurację pytest i Ruff,
- oficjalny pakiet OpenAI jako jedyną integrację runtime.

## Czego teraz nie budujemy

Obecny zakres nie obejmuje integracji z Instagramem, publikowania treści,
autonomicznych agentów, generowania assetów przez AI, TTS, muzyki, bazy danych,
Dockera, LangGraph ani rozbudowanej architektury. Lokalny renderer składa
istniejące assety w niemy film MP4, który nadal wymaga kontroli człowieka.

## Struktura projektu

```text
instagram-ai-factory/
├── data/
│   ├── input/            # dane wejściowe
│   └── output/           # generowane wyniki (poza kontrolą wersji)
├── docs/                 # dokumentacja produktu i architektury
├── prompts/              # przyszłe szablony promptów
├── scripts/              # przyszłe skrypty pomocnicze
├── src/
│   └── instagram_ai_factory/
│       ├── campaign.py
│       ├── asset_errors.py
│       ├── asset_pipeline.py
│       ├── asset_provider.py
│       ├── asset_validation.py
│       ├── generator.py
│       ├── ffmpeg_renderer.py
│       ├── __init__.py
│       ├── main.py
│       ├── models.py
│       ├── openai_generator.py
│       ├── openai_research_generator.py
│       ├── pipeline.py
│       ├── research_generator.py
│       ├── research_scoring.py
│       ├── research_validation.py
│       ├── render_errors.py
│       ├── render_plan.py
│       ├── render_validation.py
│       ├── renderer_errors.py
│       ├── renderer_validation.py
│       ├── storage.py
│       ├── validation.py
│       └── video_plan.py
├── tests/                # testy automatyczne
└── pyproject.toml        # konfiguracja projektu i narzędzi
```

## Instalacja

Wymagany jest Python 3.11 lub nowszy.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Generator `template` działa lokalnie bez internetu i bez klucza API. Generator
`openai` wymaga zmiennej środowiskowej `OPENAI_API_KEY`. Pusty wpis znajduje
się w `.env.example`; projekt nie wczytuje plików `.env` automatycznie.

Windows CMD:

```cmd
set OPENAI_API_KEY=...
```

PowerShell:

```powershell
$env:OPENAI_API_KEY="..."
```

Pexels jest używany wyłącznie przez opcjonalną komendę `prepare-assets`. Klucz
również pozostaje tylko w środowisku procesu:

```powershell
$env:PEXELS_API_KEY="..."
```

## Uruchomienie CLI

Sprawdzenie gotowości środowiska:

```powershell
instagram-ai-factory
```

Oczekiwany komunikat:

```text
Instagram AI Factory – MVP environment ready
```

Wygenerowanie pakietu domyślnym generatorem szablonowym:

```powershell
instagram-ai-factory generate --input data/input/example_brief.json
```

Jawny wybór generatora szablonowego:

```powershell
instagram-ai-factory generate `
  --input data/input/example_brief.json `
  --generator template
```

Wybór generatora OpenAI:

```powershell
instagram-ai-factory generate `
  --input data/input/example_brief.json `
  --generator openai
```

Komenda wypisuje ścieżkę katalogu utworzonego w `data/output/<content_id>/`.
Ponowne wygenerowanie tego samego pakietu jest domyślnie blokowane. Świadome
zastąpienie jego czterech plików wymaga flagi:

```powershell
instagram-ai-factory generate `
  --input data/input/example_brief.json `
  --overwrite
```

### Research trendów

Research jest osobnym, opcjonalnym etapem przed generowaniem pakietu treści.
W MVP sygnały są wpisywane ręcznie do pliku JSON — aplikacja niczego nie pobiera
z Instagrama, TikToka ani Google Trends.

Domyślny, działający offline research szablonowy:

```powershell
instagram-ai-factory research `
  --input data/input/example_research.json `
  --generator template
```

Research przez OpenAI, bez zmiany kontraktu wyniku:

```powershell
instagram-ai-factory research `
  --input data/input/example_research.json `
  --generator openai
```

Komenda zapisuje `data/output/<research_id>/research.json` i wypisuje ścieżkę
katalogu. Istniejący wynik można zastąpić wyłącznie jawnie:

```powershell
instagram-ai-factory research `
  --input data/input/example_research.json `
  --generator template `
  --overwrite
```

Wejście zawiera kontekst produktu, rynek, co najmniej jedną platformę
(`instagram` lub `tiktok`) oraz co najmniej jeden ręcznie opisany sygnał.
Każdy sygnał ma źródło, temat, opis, oceny świeżości i momentum oraz dowód.
Przykładowe dane są jawnie fikcyjne i nie odnoszą się do konkretnych twórców.

Wynik zawiera przeanalizowane sygnały, dokładnie pięć pomysłów, surowe składowe
punktacji, obliczony przez aplikację `total_score` i dokładnie jedną rekomendację.
Model OpenAI nie może podać `total_score`, rekomendacji ani wymyślać dowodów.
`prompt_version` występuje tylko dla wyniku OpenAI.

Punktacja jest heurystyką porównawczą, a nie prognozą zasięgu. Jawne wagi sumują
się do 100%: `trend_fit` 20%, `product_fit` 25%, `hook_strength` 15%,
`production_ease` 10%, platform fit łącznie 15% i `compliance_safety` 15%.
Przy jednej platformie otrzymuje ona pełne 15%; przy Instagramie i TikToku każda
otrzymuje 7,5%. System nie twierdzi, że przewiduje virale; wynik wymaga oceny
człowieka.

### Połączony pakiet kampanii

Komenda `create-content` łączy oba etapy bez plików pośrednich. Najpierw tworzy
`ResearchResult` i wybiera rekomendowany pomysł, a następnie przekazuje ten obiekt
bezpośrednio w pamięci do generatora treści. Dopiero po sukcesie obu etapów
zapisuje jeden kompletny pakiet.

Wariant całkowicie offline i deterministyczny:

```powershell
instagram-ai-factory create-content `
  --research-input data/input/example_research.json `
  --brief-input data/input/example_brief.json `
  --research-generator template `
  --content-generator template
```

Wariant wykorzystujący OpenAI w obu etapach:

```powershell
instagram-ai-factory create-content `
  --research-input data/input/example_research.json `
  --brief-input data/input/example_brief.json `
  --research-generator openai `
  --content-generator openai
```

`research` zapisuje samodzielny wynik analizy, `generate` tworzy treść wyłącznie
z briefu, natomiast `create-content` automatycznie rozwija rekomendowany pomysł
researchu. Pola produktu i odbiorcy wspólne dla obu wejść muszą być identyczne po
usunięciu zewnętrznych spacji. Istniejący pakiet kampanii wymaga `--overwrite`.

Pakiet `data/output/<campaign_id>/` zawiera:

- `research.json`,
- `idea.md`,
- `script.md`,
- `caption.md`,
- `video_plan.json`,
- `metadata.json`.

`campaign_id` zależy deterministycznie od obu wejść, ale nie od wybranych
generatorów. Metadane łączą identyfikatory, metody i wersje promptów obu etapów,
wybrany kąt, wynik rekomendowanego pomysłu i platformy docelowe. Pełny rationale
pozostaje wyłącznie w `research.json`.

`video_plan.json` jest kontraktem między generatorem treści a dalszym pipeline'em
assetów i renderowania. Opisuje pionowy materiał `9:16` o długości 15–30 sekund,
4–7 ciągłych scen, polski voiceover, tekst ekranowy, przejścia oraz sposób
pozyskania assetu. Plan OpenAI powstaje w tym samym wywołaniu Structured Outputs
co `idea`, `script` i `caption`; generator template tworzy deterministycznie pięć
scen po 4 sekundy. `full_voiceover` zawsze składa aplikacja z voiceoverów scen.

Obsługiwane `asset_strategy` to `stock_video`, `product_image`,
`screen_recording`, `generated_image` i `text_animation`. Samo
`asset_search_query` nie uruchamia wyszukiwania. Stocki, obrazy AI i screen
recording zostaną podłączone później. Wszystkie sceny są projektowane jako
faceless content i mają `safe_zone=true`; Renderer 1.0 używa tej flagi do
zachowania stałych marginesów pod interfejs platformy. Voiceover pozostaje
tekstem i nie jest dodawany jako ścieżka audio do MP4.

Skrócony przykład:

```json
{
  "format": "short_form_vertical",
  "aspect_ratio": "9:16",
  "width": 1080,
  "height": 1920,
  "duration_seconds": 20,
  "platforms": ["instagram", "tiktok"],
  "language": "pl",
  "scenes": [
    {
      "scene_number": 1,
      "start_seconds": 0,
      "duration_seconds": 4,
      "asset_strategy": "stock_video",
      "asset_search_query": "hands organize priorities on desk",
      "voiceover": "Zacznij od trzech najważniejszych zadań.",
      "on_screen_text": "Tylko 3 priorytety",
      "transition": "cut",
      "text_position": "center",
      "safe_zone": true
    }
  ],
  "full_voiceover": "Zacznij od trzech najważniejszych zadań.",
  "production_notes": ["Zachowaj bezpieczne marginesy interfejsu."]
}
```

W pełnym pliku każda scena ma także `visual_description` i `visual_action`, a
oś czasu obejmuje komplet 4–7 scen. Wynik wymaga kontroli człowieka przed
produkcją i publikacją.

### Asset Pipeline MVP

`video_plan.json` opisuje zamiar produkcyjny sceny, natomiast
`asset_manifest.json` zapisuje konkretne materiały wybrane lub przygotowane dla
tej sceny. Pipeline nie renderuje filmu i nie zmienia kontraktu wcześniejszych
komend.

Pełny test offline:

```powershell
instagram-ai-factory prepare-assets `
  --campaign-dir data/output/planer-skupienia-campaign-1b72edc9f195 `
  --provider fixture `
  --product-assets tests/fixtures/product-assets/planer-skupienia `
  --overwrite
```

Pexels dla stock video:

```powershell
instagram-ai-factory prepare-assets `
  --campaign-dir data/output/planer-skupienia-campaign-1b72edc9f195 `
  --provider pexels `
  --product-assets data/product-assets/planer-skupienia `
  --max-candidates 5 `
  --overwrite
```

Opcja `--require-all-assets` zatrzymuje operację, jeżeli którakolwiek scena ma
status `deferred`, `missing` albo `failed`. Bez niej manifest może jawnie opisać
braki, pozostając użyteczny do ręcznego uzupełnienia.

Obsługiwane strategie:

- `stock_video` — stabilny fixture offline albo wyszukiwanie i bezpieczne
  pobranie pionowego MP4 z Pexels,
- `product_image` — wyłącznie lokalny plik `.jpg`, `.jpeg`, `.png` lub `.webp`
  z katalogu przekazanego przez użytkownika,
- `text_animation` — lokalny descriptor JSON dla Renderera 1.0,
- `generated_image` — `deferred`; brak generowania obrazów w MVP,
- `screen_recording` — `deferred`; brak automatycznego nagrywania ekranu.

Wynik rozszerza katalog kampanii:

```text
asset_manifest.json
assets/
├── ATTRIBUTION.md
├── scene-01/selected.mp4
├── scene-02/selected.mp4
├── scene-03/text_animation.json
├── scene-04/selected.png
└── scene-05/selected.png
```

Skrócony manifest:

```json
{
  "manifest_version": "1.0",
  "campaign_id": "planer-skupienia-campaign-1b72edc9f195",
  "provider": "fixture",
  "created_for_video_plan_format": "short_form_vertical",
  "scenes": [
    {
      "scene_number": 1,
      "requested_strategy": "stock_video",
      "search_query": "hands organize priorities on desk",
      "status": "ready",
      "selected_asset": {
        "provider": "fixture",
        "provider_asset_id": "fixture-stock-portrait",
        "media_type": "video",
        "local_filename": "selected.mp4",
        "sha256": "...",
        "file_size_bytes": 58
      },
      "candidates": [],
      "local_path": "assets/scene-01/selected.mp4",
      "deferred_reason": null,
      "error_code": null,
      "error_message": null
    }
  ],
  "summary": {
    "total_scenes": 5,
    "ready_scenes": 5,
    "deferred_scenes": 0,
    "missing_scenes": 0,
    "failed_scenes": 0,
    "all_required_ready": true
  }
}
```

Pełny `selected_asset` i każdy kandydat zawierają także wymagane metadane źródła,
licencji, wymiarów i deterministycznego scoringu. Ścieżki lokalne są relatywne
względem kampanii i używają `/`.

Klient Pexels korzysta z endpointu `/v1/videos/search`, jawnego timeoutu i dwóch
ograniczonych ponowień dla timeoutu, HTTP 429 oraz wybranych 5xx. Pobieranie jest
strumieniowe, ma limit 25 MB, wymaga HTTPS, hosta z allowlisty i `video/mp4`, nie
podąża za przekierowaniami i zapisuje plik tymczasowy przed atomową podmianą.
Klucz API występuje tylko w nagłówku zapytania wyszukiwania i nie trafia do URL,
manifestu, metadata ani komunikatów błędu.

Dla kolejnych scen `stock_video` pipeline preferuje jeszcze nieużywany materiał
Pexels, o ile jego wynik jest najwyżej 10 punktów niższy od najlepszego kandydata.
Wyraźnie lepsze dopasowanie ma pierwszeństwo przed różnorodnością, więc duplikat
pozostaje dozwolony, gdy nie ma nieużytej alternatywy w tym progu.

`assets/ATTRIBUTION.md` powstaje zawsze. Dla Pexels zawiera autora, stronę źródła
i informację o Pexels License, ale nigdy techniczny download URL. Osoba widoczna
w stocku nie może być przedstawiana jako użytkownik produktu, osoba polecająca
go lub dowód osiągnięcia reklamowanego rezultatu. Materiały i licencję należy
zweryfikować ręcznie przed publikacją.

### Renderer Plan MVP

`render_plan.json` jest ostatnim kontraktem przed rendererem FFmpeg.
Łączy intencję produkcyjną z `video_plan.json` z konkretnym źródłem i hashem z
`asset_manifest.json`, ale nie modyfikuje obu wejść, `metadata.json` ani katalogu
`assets/`.

```powershell
instagram-ai-factory build-render-plan `
  --campaign-dir data/output/planer-skupienia-campaign-1b72edc9f195 `
  --overwrite
```

Domyślnie wszystkie sceny muszą mieć asset ze statusem `ready`. Jawne
`--no-require-all-assets` pozwala zapisać sceny `deferred`, `missing` lub `failed`
jako `not_renderable`, aby można je było później uzupełnić.

Reguły są lokalne i deterministyczne:

- wideo używa `fit_mode=cover` oraz `trim`, gdy źródło jest wystarczająco długie,
  albo `loop`, gdy jest krótsze od sceny,
- obraz używa `fit_mode=contain` i `trim_mode=hold`,
- descriptor animacji tekstu używa `contain` i `generated`,
- scena bez assetu używa `contain`, `none` i statusu `not_renderable`.

Builder ponownie waliduje oba kontrakty, zgodność scen, `campaign_id`, format,
ścieżki lokalne, rozmiar pliku oraz SHA-256. `render_plan.json` jest zapisywany
atomowo i nie jest nadpisywany bez `--overwrite`.

Skrócony wynik:

```json
{
  "render_plan_version": "1.0",
  "campaign_id": "planer-skupienia-campaign-1b72edc9f195",
  "format": "short_form_vertical",
  "width": 1080,
  "height": 1920,
  "aspect_ratio": "9:16",
  "duration_seconds": 20,
  "fps": 30,
  "background_color": "#000000",
  "scenes": [
    {
      "scene_number": 1,
      "start_seconds": 0,
      "duration_seconds": 4,
      "end_seconds": 4,
      "source_status": "ready",
      "source_media_type": "video",
      "source_path": "assets/scene-01/selected.mp4",
      "source_sha256": "...",
      "asset_strategy": "stock_video",
      "fit_mode": "cover",
      "trim_mode": "trim",
      "on_screen_text": "Krótki tekst",
      "text_position": "center",
      "transition": "cut",
      "safe_zone": true,
      "voiceover": "Krótki voiceover sceny.",
      "render_notes": ["Scale and crop to 1080x1920 using cover."]
    }
  ],
  "summary": {
    "total_scenes": 5,
    "renderable_scenes": 5,
    "not_renderable_scenes": 0,
    "all_scenes_renderable": true,
    "total_duration_seconds": 20
  }
}
```

Plan wymaga kontroli człowieka, a następnie może zostać wykonany przez lokalny
Renderer 1.0 opisany poniżej.

### FFmpeg Renderer MVP

Renderer czyta zwalidowany `render_plan.json` i wskazane w nim lokalne pliki z
`assets/`. Nie regeneruje researchu, treści, planu wideo, manifestu ani planu
renderowania. Każdą scenę normalizuje osobno, składa timeline i dopiero po
walidacji publikuje:

```text
render_plan.json + assets/
    → FFmpeg
    → render/reel.mp4
    → render/render_report.json
```

Uruchomienie:

```powershell
instagram-ai-factory render-video `
  --campaign-dir data/output/planer-skupienia-campaign-1b72edc9f195
```

Istniejący katalog `render/` jest chroniony. Jego jawne, atomowe zastąpienie
wymaga `--overwrite`. Opcja `--keep-temp` zachowuje pliki pośrednie wyłącznie do
lokalnego debugowania, a `--font-file C:\sciezka\font.ttf` pozwala wskazać lokalny
font `.ttf` lub `.otf`. Font nie jest kopiowany do repozytorium ani outputu.

Renderer obsługuje:

- wideo `cover` z centralnym cropem oraz tryby `trim` i ograniczony czasowo
  `loop`,
- obraz `contain` na czarnym tle i statyczny `hold`,
- zamknięty descriptor tekstowy mapowany na czarne tło bez wykonywania jego
  zawartości,
- nakładkę `drawtext` z deterministycznym zawijaniem do 2–3 linii, polskimi
  znakami i pozycjami `top`, `center` lub `bottom` w bezpiecznej strefie,
- przejścia `cut`, `fade`, `zoom` i `slide`; przejścia inne niż `cut` trwają
  0,30 s bez skracania nominalnego czasu filmu.

Wynik wersji 1.0 to MP4: H.264, 1080 × 1920, 30 FPS, `yuv420p`, bez audio,
z `+faststart`. Dla `libx264` renderer używa presetu `fast` i CRF 22. Każde
źródło video/image oraz finalny plik są sprawdzane przez `ffprobe`; fałszywy lub
uszkodzony plik, także fixture mający jedynie poprawne rozszerzenie, jest celowo
odrzucany.

`render_report.json` zawiera wersję renderera, relatywną ścieżkę, parametry
strumienia, czas, rozmiar, SHA-256, wersję FFmpeg i jedynie rodzaj źródła fontu.
Nie zawiera absolutnych ścieżek, poleceń, stderr ani zmiennych środowiskowych.
Po pełnym sukcesie te same podstawowe informacje o renderze trafiają do
`metadata.json`. Film, raport i metadata są publikowane jako jedna bezpieczna
operacja; błąd podczas `--overwrite` zachowuje poprzedni poprawny render.

#### Windows prerequisite

`ffmpeg` i `ffprobe` muszą być zainstalowane lokalnie i dostępne przez `PATH`.
Repozytorium ich nie pobiera ani nie bundluje. Dostępność sprawdzisz poleceniami:

```powershell
ffmpeg -version
ffprobe -version
```

Informacje o dystrybucjach znajdują się na [oficjalnej stronie FFmpeg](https://ffmpeg.org/).

## Kontrakt briefu

Brief JSON wymaga niepustych pól tekstowych:

- `niche`,
- `product_name`,
- `product_description`,
- `audience`,
- `audience_problem`,
- `content_goal`,
- `call_to_action`,
- `affiliate_url` jako poprawny adres HTTP lub HTTPS.

Nieznane pola są odrzucane, aby kontrakt wejściowy pozostawał jednoznaczny.
Adres afiliacyjny jest zapisywany wyłącznie w `caption.md` i `metadata.json`.
Nie jest przekazywany do modelu OpenAI; aplikacja dopisuje go do zwróconego
opisu dopiero po zweryfikowaniu odpowiedzi. Obecnie wspieranym rynkiem
compliance jest Polska.

## Pakiet wynikowy

Każdy pakiet zawiera:

- `idea.md` — pomysł i kontekst treści,
- `script.md` — prosty scenariusz,
- `caption.md` — oznaczenie afiliacyjne, opis, CTA i adres afiliacyjny,
- `metadata.json` — identyfikator, dane briefu i informację o metodzie generowania.

`content_id` jest deterministyczny i bezpieczny jako nazwa katalogu. Powstaje
ze znormalizowanej nazwy produktu i krótkiego skrótu treści briefu.
Wybór generatora nie zmienia identyfikatora, dlatego utworzenie innej wersji
dla tego samego briefu wymaga jawnego `--overwrite` albo innego katalogu
`--output-dir`.

Generator OpenAI używa jednego modelu i wymaga odpowiedzi JSON z niepustymi
polami `idea`, `script` oraz `caption`. Jego metadane zawierają pełny brief,
`generation_method`, `prompt_version` i `model`, ale nie zawierają klucza API
ani surowej odpowiedzi usługi.

Każdy caption — niezależnie od wybranego generatora — ma deterministyczny układ:

```text
REKLAMA | Link afiliacyjny

[treść captionu]

[affiliate_url]
```

Oznaczenie i link są dodawane przez aplikację dokładnie raz. Model nie odpowiada
za ich obecność i nie otrzymuje ani adresu afiliacyjnego, ani tekstu oznaczenia.
Prompt 4.0 generuje po polsku, zachowuje zasady jakości i compliance dla rynku
polskiego oraz wiąże treść z opcjonalną rekomendacją researchu. Wynik nadal
wymaga ręcznej weryfikacji przed publikacją.

Stara komenda `generate` celowo zachowuje czteroplikowy kontrakt i nie tworzy
`video_plan.json`, ponieważ nie posiada rekomendowanego pomysłu ani platform z
researchu. Podstawowym miejscem planu produkcyjnego jest `create-content`.

Research OpenAI ma osobny prompt w wersji `1.0`, używa Structured Outputs i
zwraca wyłącznie pięć kandydatów z surowymi ocenami. Stabilne `idea_id`, końcowe
wyniki i rekomendacja są zawsze wyznaczane lokalnie. Surowa odpowiedź API i klucz
nie są zapisywane.

## Testy i jakość kodu

```powershell
python -m pytest
python -m ruff check .
```

## Droga do pierwszych 100 zł prowizji afiliacyjnej

1. Przygotować stabilny fundament projektu i sposób mierzenia postępu.
2. Wybrać niszę, program afiliacyjny i produkty o jasnej wartości dla odbiorców.
3. Ręcznie zweryfikować formaty treści oraz wezwania do działania.
4. Zbudować prosty, kontrolowany proces przygotowywania treści.
5. Publikować eksperymenty i mierzyć kliknięcia oraz prowizje.
6. Usprawniać wyłącznie elementy potwierdzone wynikami aż do osiągnięcia 100 zł.

Przyszłe źródła researchu mogą obejmować Instagram, TikTok i Google Trends, ale
ich automatyczne pobieranie, scraping i integracje sieciowe nie należą do tego MVP.
Projekt generuje lokalny, niemy MP4 z gotowych assetów, ale nadal nie publikuje
treści i nie zbiera analityki.
