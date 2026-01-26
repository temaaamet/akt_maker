from __future__ import annotations

import io
import json
import os
from datetime import datetime, date
from pathlib import Path

from flask import Flask, render_template, request, send_file
from docxtpl import DocxTemplate


APP_DIR = Path(__file__).resolve().parent
TEMPLATE_PATH = APP_DIR / "TEMPLATE_ACT.docx"
PERFORMERS_PATH = APP_DIR / "performers.json"

# Цена за 1 машину (фикс)
TARGET_PRICE_RUB = 10000
MIN_PRICE_RUB = 5000
MAX_PRICE_RUB = 20000


MONTHS_RU_GEN = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def money_to_str(rub: int, kop: int) -> str:
    return f"{rub} руб. {kop:02d} коп."


def rubkop_to_kop(rub: int, kop: int) -> int:
    return rub * 100 + kop


def date_to_parts(d: date) -> tuple[int, str, int]:
    return d.day, MONTHS_RU_GEN[d.month - 1], d.year


def pick_qty_and_price(total_kop: int) -> tuple[int, int] | None:
    """
    Подбирает КОЛ-ВО машин (qty) и цену за 1 машину (price_kop),
    чтобы:
      - total_kop % qty == 0 (цена получается ровно до копейки),
      - цена за 1 машину попадает в диапазон [MIN_PRICE_RUB, MAX_PRICE_RUB],
      - цена максимально близка к TARGET_PRICE_RUB.
    Возвращает (qty, price_kop) либо None.
    """
    if total_kop <= 0:
        return None

    target = TARGET_PRICE_RUB * 100
    min_p = MIN_PRICE_RUB * 100
    max_p = MAX_PRICE_RUB * 100

    # qty примерно = total / price. Берём реалистичный диапазон qty.
    min_qty = max(1, (total_kop + max_p - 1) // max_p)  # ceil(total/max_price)
    max_qty = max(1, total_kop // min_p)                # floor(total/min_price)

    best = None
    best_diff = None

    for qty in range(int(min_qty), int(max_qty) + 1):
        if total_kop % qty != 0:
            continue
        price_kop = total_kop // qty
        if not (min_p <= price_kop <= max_p):
            continue
        diff = abs(price_kop - target)
        if best is None or diff < best_diff:
            best = (qty, price_kop)
            best_diff = diff

    return best




def load_performers() -> list[dict]:
    with open(PERFORMERS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def find_performer(performers: list[dict], fio: str) -> dict | None:
    fio_norm = " ".join(fio.split()).strip()
    for p in performers:
        if "fio" in p and " ".join(p["fio"].split()).strip() == fio_norm:
            return p
    return None


def parse_int(label: str, value: str) -> int:
    try:
        return int(str(value).strip())
    except Exception:
        raise ValueError(f"Поле '{label}' должно быть числом")


app = Flask(__name__)


@app.route("/", methods=["GET"])
def index():
    performers = load_performers()
    fio_list = [p["fio"] for p in performers]
    today = date.today().isoformat()
    return render_template("form.html", fio_list=fio_list, today=today)


@app.route("/generate", methods=["POST"])
def generate():
    performers = load_performers()

    fio = (request.form.get("fio") or "").strip()
    rub_raw = (request.form.get("rub") or "").strip()
    kop_raw = (request.form.get("kop") or "").strip()
    act_date_raw = (request.form.get("act_date") or "").strip()  # YYYY-MM-DD

    error = None
    if not fio:
        error = "Выбери ФИО."
    elif not rub_raw:
        error = "Впиши рубли."
    elif kop_raw == "":
        error = "Впиши копейки (можно 0)."
    elif not act_date_raw:
        error = "Выбери дату акта."

    if error:
        fio_list = [p["fio"] for p in performers]
        return render_template("form.html", fio_list=fio_list, today=date.today().isoformat(), error=error), 400

    p = find_performer(performers, fio)
    if not p:
        fio_list = [pp["fio"] for pp in performers]
        return render_template("form.html", fio_list=fio_list, today=date.today().isoformat(), error="Не нашёл это ФИО в списке."), 400

    # Валидация денег
    rub = parse_int("Рубли", rub_raw)
    kop = parse_int("Копейки", kop_raw)

    if rub < 0:
        return render_template("form.html", fio_list=[pp["fio"] for pp in performers], today=date.today().isoformat(), error="Рубли не могут быть меньше 0."), 400
    if kop < 0 or kop > 99:
        return render_template("form.html", fio_list=[pp["fio"] for pp in performers], today=date.today().isoformat(), error="Копейки должны быть от 0 до 99."), 400

    # Дата акта
    try:
        act_date = datetime.strptime(act_date_raw, "%Y-%m-%d").date()
contract_number_clean = p["contract_number"].replace(" ", "").replace("/", "").replace("-", "")
act_date_clean = act_date.strftime("%d%m%Y")
act_number = f"{contract_number_clean}{act_date_clean}"
    except Exception:
        return render_template("form.html", fio_list=[pp["fio"] for pp in performers], today=date.today().isoformat(), error="Дата должна быть в формате ГГГГ-ММ-ДД."), 400

    act_day, act_month, act_year = date_to_parts(act_date)

    # Расчёты: подбираем qty и цену за 1 машину так, чтобы сумма делилась ровно (до копейки),
    # а цена была в диапазоне MIN_PRICE_RUB–MAX_PRICE_RUB и ближе всего к TARGET_PRICE_RUB.
    entered_kop = rubkop_to_kop(rub, kop)
    if entered_kop <= 0:
        fio_list = [pp["fio"] for pp in performers]
        return render_template("form.html", fio_list=fio_list, today=date.today().isoformat(), error="Сумма должна быть больше 0."), 400

    picked = pick_qty_and_price(entered_kop)
    if picked is None:
        fio_list = [pp["fio"] for pp in performers]
        return render_template(
            "form.html",
            fio_list=fio_list,
            today=date.today().isoformat(),
            error=f"Не могу подобрать цену за машину в диапазоне {MIN_PRICE_RUB}–{MAX_PRICE_RUB} руб., чтобы сумма делилась ровно до копейки. Попробуй другую сумму."
        ), 400

    qty, price_kop = picked

    # В акте сумма = ровно введённая
    total_kop = entered_kop
    total_rub = total_kop // 100
    total_kop_rem = total_kop % 100

    price_rub = price_kop // 100
    price_kop_rem = price_kop % 100

    # Номер акта всегда 1
    act_number = 1

    context = {
        # акт
        "act_number": act_number,
        "act_day": act_day,
        "act_month": act_month,
        "act_year": act_year,

        # исполнитель
        "contractor_name": p["fio"],
        "contractor_inn": p["inn"],

        # договор
        "contract_number": p["contract_number"],
        "contract_date": p.get("contract_date", ""),

        # расчёты
        "qty": int(qty),
        "price_per_unit": money_to_str(int(price_rub), int(price_kop_rem)),
        "total_sum": money_to_str(int(total_rub), int(total_kop_rem)),
        "total_words": f"{int(total_rub)} РУБ. {int(total_kop_rem):02d} КОП.",
    }

    doc = DocxTemplate(str(TEMPLATE_PATH))
    doc.render(context)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    download_name = f"Акт_1_{fio.replace(' ', '_')}_{act_date.strftime('%Y-%m-%d')}.docx"
    return send_file(
        buf,
        as_attachment=True,
        download_name=download_name,
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


if __name__ == "__main__":
    # localhost:5000
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=True)
