# Instagram AI Factory

Instagram AI Factory to rozwijany etapami system wspierający tworzenie treści
afiliacyjnych na Instagramie. Pierwszy cel biznesowy projektu to osiągnięcie
100 zł prowizji afiliacyjnej.

## Obecny zakres MVP

Na tym etapie projekt zapewnia pierwszy działający przepływ produktu:

- pakiet Python w układzie `src`,
- walidację briefu afiliacyjnego zapisanego jako JSON,
- deterministyczne utworzenie pakietu treści z prostych szablonów,
- zapis `idea.md`, `script.md`, `caption.md` i `metadata.json`,
- ochronę istniejących pakietów przed niejawnym nadpisaniem,
- CLI uruchamiające cały przepływ,
- testy automatyczne,
- konfigurację pytest i Ruff,
- brak zależności runtime poza standardową biblioteką Pythona.

## Czego teraz nie budujemy

Obecny zakres nie obejmuje AI ani LLM, integracji z Instagramem, publikowania
treści, autonomicznych agentów, generowania grafik lub wideo, zewnętrznych API,
bazy danych, Dockera, LangGraph ani rozbudowanej architektury. Treści powstają
z jawnych, deterministycznych szablonów i wymagają dalszej obróbki przez
człowieka.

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
│       ├── generator.py
│       ├── __init__.py
│       ├── main.py
│       ├── models.py
│       ├── pipeline.py
│       ├── storage.py
│       └── validation.py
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

## Uruchomienie CLI

Sprawdzenie gotowości środowiska:

```powershell
instagram-ai-factory
```

Oczekiwany komunikat:

```text
Instagram AI Factory – MVP environment ready
```

Wygenerowanie pakietu z przykładowego briefu:

```powershell
instagram-ai-factory generate --input data/input/example_brief.json
```

Komenda wypisuje ścieżkę katalogu utworzonego w `data/output/<content_id>/`.
Ponowne wygenerowanie tego samego pakietu jest domyślnie blokowane. Świadome
zastąpienie jego czterech plików wymaga flagi:

```powershell
instagram-ai-factory generate `
  --input data/input/example_brief.json `
  --overwrite
```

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

## Pakiet wynikowy

Każdy pakiet zawiera:

- `idea.md` — pomysł i kontekst treści,
- `script.md` — prosty scenariusz,
- `caption.md` — opis, CTA i adres afiliacyjny,
- `metadata.json` — identyfikator, dane briefu i informację o metodzie generowania.

`content_id` jest deterministyczny i bezpieczny jako nazwa katalogu. Powstaje
ze znormalizowanej nazwy produktu i krótkiego skrótu treści briefu.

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
