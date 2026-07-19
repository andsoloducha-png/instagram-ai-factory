# Instagram AI Factory

Instagram AI Factory to rozwijany etapami system wspierający tworzenie treści
afiliacyjnych na Instagramie. Pierwszy cel biznesowy projektu to osiągnięcie
100 zł prowizji afiliacyjnej.

## Obecny zakres MVP

Na tym etapie projekt zapewnia wyłącznie prosty fundament techniczny:

- pakiet Python w układzie `src`,
- podstawowe CLI potwierdzające gotowość środowiska,
- test automatyczny,
- konfigurację pytest i Ruff,
- miejsce na dokumentację, prompty, dane wejściowe, wyniki i skrypty.

## Czego teraz nie budujemy

Obecny zakres nie obejmuje integracji z Instagramem, publikowania treści,
autonomicznych agentów, generowania grafik lub wideo, zewnętrznych API, bazy
danych, Dockera, LangGraph ani rozbudowanej architektury.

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
│       ├── __init__.py
│       └── main.py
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

```powershell
instagram-ai-factory
```

Oczekiwany komunikat:

```text
Instagram AI Factory – MVP environment ready
```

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
