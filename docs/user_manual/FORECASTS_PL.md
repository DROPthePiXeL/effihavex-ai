# Prognozy produkcji PV i obciążenia bazowego

Zaloguj się jako administrator i otwórz **EffiHavex AI → Monitorowanie →
Prognozy**. Możesz przygotować prognozę dla jednego lub obu źródeł.
Obliczenia odbywają się lokalnie w integracji, bez dodatkowego silnika.

## Wybierz źródła

1. W polu **Produkcja PV** wybierz czujnik mocy wytwarzanej przez
   instalację fotowoltaiczną, np. z falownika.
2. W polu **Obciążenie bazowe** wybierz czujnik mierzący bezpośrednio
   pobór odbiorników, które chcesz uwzględnić w obciążeniu bazowym.
   Bilans sieci uwzględnia też m.in. produkcję PV. Jeśli masz tylko
   licznik sieciowy, pozostaw to pole puste.
3. Sprawdź, czy czujniki podają nieujemne wartości w watach (W) lub
   kilowatach (kW). Dla każdego źródła wybierz inną encję.
4. Wybierz **Zapisz źródła**, a następnie **Wygeneruj prognozę**.

## Odczytaj wynik

Tabela obejmuje 24 godziny od następnej pełnej godziny UTC. Każdy wiersz
podaje prognozowaną średnią moc w kW dla jednej godziny. Wykresy i tabela
używają strefy czasowej Home Assistanta widocznej w nagłówku. Gdy strefa
jest niedostępna, panel używa UTC. Przy jesiennej zmianie czasu w Polsce
godziny **02:00 GMT+2** i **02:00 GMT+1** oznaczają dwa różne momenty.

Sprawdź, dla ilu z ostatnich 336 godzin (14 dni) dostępne były poprawne
dane. Przy ponownym żądaniu dla tych samych źródeł integracja może zwrócić
poprzedni wynik przez maksymalnie pięć minut, do najbliższej pełnej
godziny UTC.

- **Profil dobowy** podaje medianę co najmniej trzech średnich z tej
  samej godziny w strefie czasowej Home Assistanta. Przykładowo odczyty
  0,4 kW, 0,6 kW i 1,1 kW dają prognozę 0,6 kW.
- **Profil tygodniowy** ma pierwszeństwo, gdy co najmniej trzy pomiary
  pasują także do dnia tygodnia.
- **Ostatni odczyt godzinowy** dotyczy tylko obciążenia bazowego. Przy
  zbyt małej liczbie pomiarów program może użyć ostatniej średniej,
  jeśli od końca tej godziny do początku prognozowanego przedziału
  upływa najwyżej sześć godzin.
- **Brak prognozy** oznacza lukę w danych. Wartość **0 kW** oznacza,
  że dostępne dane pozwoliły oszacować moc na zero.

## Sprawdź dokładność prognozy

Po zakończeniu prognozowanej godziny i zapisaniu jej pomiaru przez
Recorder wygeneruj kolejny raport. Przy źródle pojawi się **Średni błąd
bezwzględny** w kW oraz liczba porównanych godzin. Im mniejszy błąd,
tym bliższe były prognozy rzeczywistym pomiarom. Dla przykładu prognoza
1,2 kW i pomiar 0,9 kW dają błąd 0,3 kW dla tej godziny.

Dla każdego źródła program sprawdza do 72 ostatnich zapisanych prognoz
i pomiary z ostatnich 14 dni. Uwzględnia wyłącznie prognozy zgodne
z aktualną konfiguracją. Każdą godzinę liczy raz, wybierając ostatnią
prognozę dostępną najpóźniej w chwili rozpoczęcia tej godziny.
Wskaźnik pojawia się po pierwszym takim porównaniu.

## Gdy brakuje danych

Sprawdź, czy Recorder zapisuje wybraną encję i czy czujnik udostępnia
statystyki godzinowe mocy. Pomocny jest atrybut `state_class: measurement`.
Nowy czujnik może potrzebować kilku dni, zanim powstanie profil dobowy.
[Statystyki długoterminowe Home Assistanta](https://www.home-assistant.io/docs/configuration/long-term-statistics/)
