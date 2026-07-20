# Architektura

## Założenia

Projekt jest pojedynczym pakietem Python w układzie `src`. Domyślny generator
korzysta wyłącznie ze standardowej biblioteki i deterministycznych szablonów.
Opcjonalny generator OpenAI używa oficjalnego SDK i Responses API. Nie ma
agentów, routingu wielu modeli ani integracji z Instagramem.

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

## Komponenty

- `models.py` definiuje dataclasses `ContentBrief` i `ContentPackage`.
- `validation.py` wczytuje JSON i egzekwuje kontrakt briefu.
- `generator.py` tworzy bezpieczny `content_id`, obsługuje generator szablonowy,
  współdzieloną sanitizację i finalizację captionu oraz prosty wybór `template`
  albo `openai`.
- `openai_generator.py` buduje dane bez URL afiliacyjnego, wywołuje jeden model,
  waliduje odpowiedź JSON i mapuje ją do `ContentPackage`.
- `storage.py` zapisuje cztery pliki i chroni istniejący katalog przed
  nadpisaniem.
- `pipeline.py` łączy wczytanie, generowanie i zapis w jeden przepływ.
- `main.py` udostępnia CLI i obsługuje błędy na granicy aplikacji.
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

## Ograniczenia MVP

Nie ma publikacji, multimediów ani trwałego rejestru poza plikami. Generator
OpenAI ma jeden model, jeden prompt, brak retry, streamingu i konfiguracji
providerów. Compliance obejmuje obecnie wyłącznie rynek polski i nie jest osobnym
silnikiem prawnym. Pakiety są materiałem do ręcznej weryfikacji i dalszej obróbki.
