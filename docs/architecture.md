# Architektura

## Założenia

Projekt jest pojedynczym pakietem Python w układzie `src`. Pipeline korzysta
wyłącznie ze standardowej biblioteki i deterministycznych szablonów. Nie
wykonuje wywołań do modeli AI, zewnętrznych API ani Instagrama.

## Przepływ danych

```text
brief JSON
    ↓
wczytanie i walidacja
    ↓
ContentBrief
    ↓
deterministyczne szablony
    ↓
ContentPackage
    ↓
data/output/<content_id>/
```

## Komponenty

- `models.py` definiuje dataclasses `ContentBrief` i `ContentPackage`.
- `validation.py` wczytuje JSON i egzekwuje kontrakt briefu.
- `generator.py` tworzy bezpieczny `content_id` oraz trzy treści i metadane.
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

## Ograniczenia MVP

Szablony nie są generowaniem AI i nie oceniają jakości marketingowej treści.
Nie ma publikacji, multimediów, trwałego rejestru poza plikami ani integracji
zewnętrznych. Pakiety są materiałem do ręcznej weryfikacji i dalszej obróbki.
