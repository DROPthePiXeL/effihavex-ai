# Testowanie wersji deweloperskiej EffiHavex AI

1. Zrób kopię zapasową Home Assistant. Rozpakuj ZIP integracji w katalogu
   konfiguracji, aby `custom_components/effihavex_ai/manifest.json` był
   dostępny bez dodatkowego podkatalogu z nazwą archiwum. Przy aktualizacji
   zastąp katalog integracji. Uruchom ponownie Core po zmianie plików
   Pythona lub manifestu. Po zmianach wyłącznie w panelu zacznij od
   odświeżenia przeglądarki.
2. Zaloguj się jako administrator i otwórz **EffiHavex AI → System →
   Diagnostyka**. Sprawdź identyfikator kompilacji, odśwież dane i użyj
   przycisku kopiowania raportu lub eksportu diagnostyki.
3. Jeśli wystąpi błąd, komunikaty integracji znajdziesz w **Ustawienia →
   System → Dzienniki**. Narzędzia przeglądarki otworzysz klawiszem
   `F12`. Podaj wersję i widok, czynność, oczekiwany oraz rzeczywisty
   rezultat. Dołącz tylko informacje potrzebne do odtworzenia usterki.
4. Silnik obliczeń ma osobny pakiet. Zainstaluj go zgodnie z instrukcją
   ręcznej walidacji na instancji testowej, gdy potrzebujesz funkcji
   obliczeniowych. [Instrukcja silnika](../development/MANUAL_APP_VALIDATION.md)
5. Jeśli potrzebujesz wrócić do wcześniejszej wersji, użyj odpowiedniej
   kopii zapasowej, przywróć poprzedni katalog integracji i zrestartuj Core.

Kompilacja deweloperska blokuje sterowanie fizyczne.
