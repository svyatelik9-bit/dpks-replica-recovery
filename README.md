# Відновлення реплік даних після відмови сервера

Курсова робота з дисципліни «Дослідження і проєктування комп’ютерних систем».

**Тема:** «Відновлення реплік даних після відмови сервера в масштабованому кластері з додатковими міжгруповими зв’язками».


## Вимоги

- Python **3.10 або новіший**. Перевірено на Python 3.14.4.
- Для симулятора, тестів та розрахунків достатньо стандартної бібліотеки Python.
- Для повторної побудови графіків потрібен Matplotlib. У дослідженні використовувався Matplotlib 3.10.7.

Встановлення залежності для графіків у віртуальному середовищі:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

У Windows середовище активується командою `.venv\Scripts\activate`, а замість `python3` зазвичай використовується `python`.

## Швидка перевірка

```bash
python3 -B -m unittest discover -s tests -v
python3 -B -m replica_sim.demo
python3 -B -m replica_sim.demo --exchange
```

Набір містить **32 тести**. Перша демонстрація відновлює дві копії в модулі з 16 серверами; друга показує масові обміни після відмови одного сервера.

## Відтворення результатів

Готові результати включено в комплект; для перегляду записки перерахунок не потрібен. Для незалежної перевірки:

```bash
python3 -B -m replica_sim.experiments --output results/recovery_repeat
python3 -B -m replica_sim.metrics --output results/topology_repeat
python3 -B -m replica_sim.extended_analysis --output results/extended_repeat
```

Повторна побудова ілюстрацій **із нових CSV**, якщо виконано команди вище:

```bash
python3 -B -m replica_sim.figures --topology results/topology_repeat/metrics.csv --recovery results/recovery_repeat/summary.csv --output results/figures_repeat
python3 -B -m replica_sim.extended_figures --input results/extended_repeat --output results/extended_figures_repeat
```

Експортери не перезаписують готові результати. Для наступного повтору потрібно вибрати іншу вихідну папку. Папки повторних запусків виключені з Git через `.gitignore`.

## Ключові файли для перевірки коду

- `replica_sim/topology.py` — графи та алгоритм ONE-TO-ONE.
- `replica_sim/exchange.py` — ONE-TO-ALL і ALL-TO-ALL.
- `replica_sim/recovery.py` — черги каналів, FIFO, пріоритет і тривалість передач.
- `replica_sim/experiments.py` — базова серія експериментів.
- `replica_sim/metrics.py` — характеристики графів.
- `replica_sim/extended_analysis.py` — додаткові перевірки й аналіз даних.

Деталі структури: [`replica_sim/README.md`](replica_sim/README.md).

## Межі моделі

Раунди моделі не є мілісекундами реальної мережі. Основний сценарій має одну відмову сервера, фіксовані джерела й отримувачів реплік, без клієнтського трафіку та дискових затримок. Додатковий аналіз відмов не є оцінкою ймовірності безвідмовної роботи. У перевірці повільних каналів маршрути залишаються найкоротшими за кількістю переходів.

