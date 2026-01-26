
from __future__ import annotations

import io
import json
import os
from datetime import datetime, date
from pathlib import Path
import zipfile

from flask import Flask, render_template, request, send_file
from docxtpl import DocxTemplate

APP_DIR = Path(__file__).resolve().parent
TEMPLATE_MG = APP_DIR / "TEMPLATE_MG.docx"
TEMPLATE_SV = APP_DIR / "TEMPLATE_SV.docx"
PERFORMERS = APP_DIR / "performers.json"

TARGET = 10000
MIN_P = 5000
MAX_P = 20000

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня",
          "июля", "августа", "сентября", "октября", "ноября", "декабря"]

def money(r, k): return f"{r} руб. {k:02d} коп."
def to_kop(r, k): return r * 100 + k
def parts(d): return d.day, MONTHS[d.month-1], d.year

def pick(total_kop):
    if total_kop <= 0: return None
    t = TARGET * 100; mn = MIN_P * 100; mx = MAX_P * 100
    minq = max(1, (total_kop + mx - 1) // mx)
    maxq = max(1, total_kop // mn)
    best, diff = None, float('inf')
    for q in range(int(minq), int(maxq)+1):
        if total_kop % q != 0: continue
        pk = total_kop // q
        if not (mn <= pk <= mx): continue
        dd = abs(pk - t)
        if dd < diff:
            best, diff = (q, pk), dd
    return best

def load(): 
    with open(PERFORMERS, "r", encoding="utf-8") as f: return json.load(f)

def find(fios, fio):
    n = " ".join(fio.split()).strip()
    for p in fios:
        if "fio" in p and " ".join(p["fio"].split()).strip() == n:
            return p
    return None

def intv(l, v):
    try: return int(str(v).strip())
    except: raise ValueError(f"{l} — число")

app = Flask(__name__)

@app.route("/", methods=["GET"])
def home():
    return render_template("form.html", fio_list=[p["fio"] for p in load()], today=date.today().isoformat())

@app.route("/generate", methods=["POST"])
def gen():
    ps = load()
    fio = request.form.get("fio", "").strip()
    dt_raw = request.form.get("act_date", "").strip()
    mgr = request.form.get("sum_mg_rub", "").strip()
    mgk = request.form.get("sum_mg_kop", "0").strip()
    svr = request.form.get("sum_sv_rub", "").strip()
    svk = request.form.get("sum_sv_kop", "0").strip()

    if not fio or not dt_raw:
        return render_template("form.html", fio_list=[p["fio"] for p in ps], today=date.today().isoformat(), error="ФИО или дата"), 400

    p = find(ps, fio)
    if not p: return render_template("form.html", fio_list=[pp["fio"] for pp in ps], today=date.today().isoformat(), error="ФИО нет"), 400

    try:
        dt = datetime.strptime(dt_raw, "%Y-%m-%d").date()
        day, mon, year = parts(dt)
        dstr = dt.strftime("%d%m%Y")
        cn_mg = p["contract_number"].replace(" ", "").replace("/", "").replace("-", "")
        cn_sv = p["contract_number_sv"].replace(" ", "").replace("/", "").replace("-", "")
        num_mg = f"{cn_mg}{dstr}"
        num_sv = f"{cn_sv}{dstr}"
    except:
        return render_template("form.html", fio_list=[pp["fio"] for pp in ps], today=date.today().isoformat(), error="Дата ГГГГ-ММ-ДД"), 400

    kmg = to_kop(intv("МГ руб", mgr), intv("МГ коп", mgk))
    ksv = to_kop(intv("СВ руб", svr), intv("СВ коп", svk))

    if kmg <= 0 and ksv <= 0:
        return render_template("form.html", fio_list=[pp["fio"] for pp in ps], today=date.today().isoformat(), error="Сумма >0"), 400

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        if kmg > 0:
            res = pick(kmg)
            if not res: return render_template("form.html", fio_list=[pp["fio"] for pp in ps], today=date.today().isoformat(), error="МГ — нет цены"), 400
            q, pk = res
            tr = kmg // 100; tk = kmg % 100; pr = pk // 100; pkrem = pk % 100
            ctx = {
                "act_number": num_mg, "act_day": day, "act_month": mon, "act_year": year,
                "contractor_name": p["fio"], "contractor_inn": p["inn"],
                "contract_number": p["contract_number"], "contract_date": p.get("contract_date", ""),
                "qty": int(q), "price_per_unit": money(int(pr), int(pkrem)),
                "total_sum": money(int(tr), int(tk)),
                "total_words": f"{int(tr)} РУБ. {int(tk):02d} КОП."
            }
            d = DocxTemplate(str(TEMPLATE_MG))
            d.render(ctx)
            b = io.BytesIO(); d.save(b); b.seek(0)
            z.writestr(f"Акт_МГ_{num_mg}_{fio.replace(' ', '_')}_{dt.strftime('%Y-%m-%d')}.docx", b.getvalue())

        if ksv > 0:
            res = pick(ksv)
            if not res: return render_template("form.html", fio_list=[pp["fio"] for pp in ps], today=date.today().isoformat(), error="СВ — нет цены"), 400
            q, pk = res
            tr = ksv // 100; tk = ksv % 100; pr = pk // 100; pkrem = pk % 100
            ctx = {
                "act_number": num_sv, "act_day": day, "act_month": mon, "act_year": year,
                "contractor_name": p["fio"], "contractor_inn": p["inn"],
                "contract_number": p["contract_number_sv"], "contract_date": p.get("contract_date", ""),
                "qty": int(q), "price_per_unit": money(int(pr), int(pkrem)),
                "total_sum": money(int(tr), int(tk)),
                "total_words": f"{int(tr)} РУБ. {int(tk):02d} КОП."
            }
            d = DocxTemplate(str(TEMPLATE_SV))
            d.render(ctx)
            b = io.BytesIO(); d.save(b); b.seek(0)
            z.writestr(f"Акт_СВ_{num_sv}_{fio.replace(' ', '_')}_{dt.strftime('%Y-%m-%d')}.docx", b.getvalue())

    zbuf.seek(0)
    return send_file(zbuf, as_attachment=True, download_name=f"Акты_{fio.replace(' ', '_')}_{dt.strftime('%Y-%m-%d')}.zip", mimetype="application/zip")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=True)