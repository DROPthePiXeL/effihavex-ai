# Kiedy włączyć odbiornik?

W **EffiHavex AI → Optymalizacja → Edytor strategii** porównasz koszt
pracy jednego urządzenia w różnych godzinach. Porównanie jest dostępne
dla administratora w trybie monitorowania lub doradczym. Wstrzymanie
rekomendacji blokuje również nowe porównania.

## Przygotuj dane

1. W **Monitorowanie → [Prognozy](FORECASTS_PL.md)** zapisz dwa różne
   czujniki mocy w W lub kW. Pierwszy mierzy produkcję PV, a drugi pobór
   bazowy bez analizowanego odbiornika. Bilans sieci nie zastępuje
   żadnego z tych pomiarów. Sprawdź, czy Recorder ma statystyki godzinowe.
2. W **Optymalizacja → [Taryfy](TARIFF_PROFILES.md)** zapisz aktywny
   profil. Podaj ręcznie stawki zakupu i sprzedaży za kWh oraz ewentualne
   godziny obowiązywania innych stawek. Bieżąca cena odczytana z encji
   nie określa ceny w przyszłej godzinie.

## Porównaj godziny

1. W **Edytorze strategii** wpisz moc odbiornika w kW. Dla urządzenia
   o mocy 1500 W wpisz **1,5**.
2. Wybierz czas nieprzerwanej pracy od 1 do 12 pełnych godzin. Ustaw
   horyzont od czasu pracy do 24 godzin. Dla 2 godzin pracy w horyzoncie
   4 godzin program porówna 3 możliwe terminy rozpoczęcia.
3. Kliknij **Porównaj godziny**. Program przygotuje lokalne prognozy lub
   użyje zgodnego wyniku sprzed maksymalnie pięciu minut. Odczytaj
   wyróżniony termin, szacowany koszt i ilość energii z sieci oraz PV.
   Przy remisie program wybierze wcześniejszy termin.

Pierwszy start przypada na następną pełną godzinę UTC. Panel pokazuje
czas w strefie Home Assistanta. Wynik wygasa z chwilą pierwszego startu.
Po zmianie źródeł lub taryfy ponownie porównaj godziny.

### Jak powstaje koszt

Przykład dla 1 kW przez 2 godziny przy zakupie po 0,75 zł/kWh i sprzedaży
po 0,20 zł/kWh. Odbiornik zużyje 2 kWh. Energia z nadwyżki PV zmniejsza
przychód ze sprzedaży.

| Start | Z sieci | Z nadwyżki PV | Szacowany koszt |
|---|---:|---:|---:|
| Pierwsza godzina | 1,2 kWh | 0,8 kWh | 1,06 zł |
| Godzinę później | 0,2 kWh | 1,8 kWh | 0,51 zł |

W tym przykładzie późniejszy termin obniża szacowany koszt o 0,55 zł.
Gdy stawka zmienia się w trakcie godziny, każda cena obowiązuje przez
odpowiednią część tej godziny. Program zakłada stałą moc w każdej godzinie.

### Co oznaczają luki

Termin wymaga prognozy dla każdej godziny pracy. Cena zakupu jest potrzebna
tylko dla energii pobranej z sieci, a cena sprzedaży tylko dla wykorzystanej
nadwyżki PV. W tabeli sprawdzisz, której wartości brakuje. Program wybiera
najtańszy spośród wycenionych terminów. Gdy brakuje wyceny pierwszego
terminu, nie podaje oszczędności względem niego.

Porównanie nie uruchamia urządzenia i nie tworzy automatyzacji. Pomija
akumulator, inne sterowane odbiorniki, opłaty stałe, opłaty za moc
szczytową oraz ograniczenia techniczne instalacji. Pokazana różnica
to szacunek oparty na prognozach. Rzeczywiste koszty mogą być inne.
