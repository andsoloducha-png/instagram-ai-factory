# Architektura

## Założenia

Projekt jest pojedynczym pakietem Python w układzie `src`. Domyślny generator
korzysta wyłącznie ze standardowej biblioteki i deterministycznych szablonów.
Opcjonalny generator OpenAI używa oficjalnego SDK i Responses API. Nie ma
agentów, routingu wielu modeli ani integracji z Instagramem.

Trend Research MVP jest równoległym, wcześniejszym przepływem. Przyjmuje ręcznie
dostarczone obserwacje i nie łączy się automatycznie z platformami.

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

## Komponenty

- `models.py` definiuje dataclasses `ContentBrief` i `ContentPackage`.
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
  waliduje odpowiedź JSON i mapuje ją do `ContentPackage`.
- `storage.py` zapisuje cztery pliki treści lub pojedynczy `research.json` oraz
  chroni istniejący katalog przed nadpisaniem.
- `pipeline.py` łączy wczytanie, generowanie i zapis dla obu przepływów.
- `main.py` udostępnia osobne komendy `generate` i `research` oraz obsługuje
  znane błędy na granicy aplikacji.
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
a następnie ponownie walidowana lokalnie. Surowa odpowiedź API nie jest
zapisywana. Prompt 2.0 wymaga polskiej treści, określonej struktury krótkiej rolki
oraz reguł jakości i compliance. Metadane zapisują stałe `prompt_version` i
`model` oraz pełny brief, ale nie pełny prompt.

Błędy braku klucza, pakietu SDK, API lub kontraktu odpowiedzi są zamieniane na
kontrolowany błąd aplikacji i prezentowane przez CLI bez tracebacka.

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

Nie ma publikacji, multimediów ani trwałego rejestru poza plikami. Generator
OpenAI ma jeden model, jeden prompt, brak retry, streamingu i konfiguracji
providerów. Compliance obejmuje obecnie wyłącznie rynek polski i nie jest osobnym
silnikiem prawnym. Pakiety są materiałem do ręcznej weryfikacji i dalszej obróbki.
Research nie publikuje treści, nie renderuje wideo i nie potwierdza realności
ręcznie wpisanych danych; zachowuje je jedynie jako audytowalny kontekst wyniku.
