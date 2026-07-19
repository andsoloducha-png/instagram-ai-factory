# Architektura

## Założenia

Projekt zaczyna jako pojedynczy pakiet Python w układzie `src`. Taki układ
oddziela kod aplikacji od testów i zapobiega przypadkowemu importowaniu kodu
bez zainstalowania pakietu.

## Komponenty

- `instagram_ai_factory.main` udostępnia minimalny punkt wejścia CLI.
- `tests` zawiera testy zachowania aplikacji.
- `prompts`, `data` i `scripts` są miejscami na przyszłe, zweryfikowane potrzeby.

Nie wprowadzamy warstw, usług ani integracji, dopóki nie wynikną z konkretnego,
potwierdzonego przypadku użycia.
