"""Симуляция винтажей CoR по матрице параметров из CSV."""
import argparse
import calendar
import csv
import math
import random
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
FIELDS = "series generation_date t a0 a1 a2 b c r CoR model h".split()


def power_curve(t, a0, a1, a2, b):
    return a2 * t**b + a1 * t + a0


def log_curve(t, a0, a1):
    return a0 + a1 * math.log(t)


def generate_error(h, c, rng):
    return abs(c * h) * rng.uniform(-1, 1)


def generate_cohorts(first, count):
    """Даты ежемесячных выдач с сохранением конца месяца."""
    end_of_month = first.day == calendar.monthrange(first.year, first.month)[1]
    for offset in range(count):
        year_shift, month_index = divmod(first.month - 1 + offset, 12)
        year, month = first.year + year_shift, month_index + 1
        last_day = calendar.monthrange(year, month)[1]
        day = last_day if end_of_month else min(first.day, last_day)
        yield date(year, month, day)


def age_in_months(cohort, report):
    months = (report.year - cohort.year) * 12 + report.month - cohort.month
    anniversary_day = min(cohort.day, calendar.monthrange(report.year, report.month)[1])
    if report.day < anniversary_day:
        months -= 1
    return months


def generate_series(row, rng):
    """Одна строка настроек задаёт кривую для всех поколений серии."""
    first = datetime.strptime(row["generation_date"], "%d.%m.%Y").date()
    report = datetime.strptime(row["rep_date"], "%d.%m.%Y").date()
    count = int(row["Ngen"])
    if count < 1 or first > report:
        raise ValueError("Проверьте Ngen и порядок дат")

    model = row["model"]
    a0, a1, c = (float(row[key]) for key in ("a0", "a1", "c"))
    if model == "power":
        a2, b = float(row["a2"]), float(row["b"])
        curve, coefficients = power_curve, (a0, a1, a2, b)
    elif model == "log":
        a2 = b = None
        curve, coefficients = log_curve, (a0, a1)
    else:
        raise ValueError("model должен быть power или log")
    if c < 0 or not all(math.isfinite(x) for x in (*coefficients, c)):
        raise ValueError("Коэффициенты должны быть конечными, c >= 0")

    for cohort in generate_cohorts(first, count):
        age = age_in_months(cohort, report)
        if age < 4:
            break
        for t in range(4, age + 1):
            h = curve(t, *coefficients)
            r = generate_error(h, c, rng)
            if not math.isfinite(h + r):
                raise ValueError("Значение CoR выходит за числовой диапазон")
            yield (row["series"], cohort.strftime("%d.%m.%Y"), t, a0, a1, a2, b,
                   c, r, h + r, model, h)


def read_config(path):
    with open(path, encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    ids = [row["series"] for row in rows]
    if not ids or not all(ids) or len(set(ids)) != len(ids):
        raise ValueError("Нужна хотя бы одна серия и уникальный номер у каждой серии")
    return rows


def generate_experiment(settings, seed=42):
    rng = random.Random(seed)
    for row in settings:
        yield from generate_series(row, rng)


def save_csv(records, path):
    with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                            dir=path.parent, delete=False) as dst:
        temp = Path(dst.name)
    try:
        with temp.open("w", encoding="utf-8-sig", newline="") as dst:
            writer = csv.writer(dst)
            writer.writerow(FIELDS)
            count = 0
            for record in records:
                writer.writerow(record)
                count += 1
        temp.replace(path)
        return count
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "series.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "vintages.csv")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.config.resolve() == args.output.resolve():
        parser.error("Входной и выходной файлы должны различаться")
    try:
        settings = read_config(args.config)
        count = save_csv(generate_experiment(settings, args.seed), args.output)
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
        parser.exit(1, f"Ошибка обработки: {exc}\n")
    print(f"Серий: {len(settings)}. Наблюдений: {count}. Файл: {args.output}")


if __name__ == "__main__":
    main()
