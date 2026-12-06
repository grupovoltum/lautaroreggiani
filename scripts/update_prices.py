"""Actualiza data/prices.json con los cierres del día y calcula las alertas.

Lo corre GitHub Actions cada día hábil (ver .github/workflows/actualizar-precios.yml).
También se puede correr a mano:  python scripts/update_prices.py
"""
import datetime as dt
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HIST_LEN = 60
ART = dt.timezone(dt.timedelta(hours=-3))  # hora de Argentina


def load(name, default=None):
    p = DATA / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def fetch_closes(tickers):
    """Devuelve {ticker: [(fecha, cierre), ...]} con los últimos cierres diarios."""
    import yfinance as yf

    df = yf.download(tickers, period="6mo", interval="1d", auto_adjust=False,
                     progress=False, threads=True, group_by="column")
    out = {}
    if df is None or df.empty:
        return out
    close = df["Close"]
    for t in tickers:
        if t not in close:
            continue
        s = close[t].dropna()
        out[t] = [(idx.date().isoformat(), round(float(v), 2)) for idx, v in s.items()]
    return out


def update_prices(plan, old, closes):
    items = dict(old.get("items", {}))
    stale = []
    dates = []
    for a in plan["assets"]:
        t = a["ticker"]
        rows = closes.get(t) or []
        if len(rows) < 2:
            stale.append(t)
            continue
        hist = [v for _, v in rows][-HIST_LEN:]
        items[t] = {"price": hist[-1], "prev": hist[-2], "date": rows[-1][0], "hist": hist}
        dates.append(rows[-1][0])
    as_of = max(dates) if dates else old.get("asOf")
    return {
        "asOf": as_of,
        "updated": dt.datetime.now(ART).isoformat(timespec="minutes"),
        "source": "Yahoo Finance vía yfinance (cierres diarios en US$)",
        "stale": stale,
        "items": items,
    }


def levels(a, plan, avg):
    r = plan["rules"]
    rule = a["rule"]
    if rule == "base":
        return None, None, None
    if rule == "dividend":
        return r["dividend"]["sell"], None, avg * r["dividend"]["alarm"]
    if rule == "risk":
        x1 = avg * r["risk"]["sell1"]
        if a.get("target"):
            x1 = min(x1, a["target"])
        return x1, avg * r["risk"]["sell2"], avg * r["risk"]["alarm"]
    return a.get("target"), None, avg * r["quality"]["alarm"]


def money(x, d=2):
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def compute_alerts(plan, prices, holdings, today):
    items = prices["items"]
    hold = {k: v for k, v in (holdings or {}).get("items", {}).items()
            if v.get("inv", 0) > 0 and v.get("avg", 0) > 0}
    alerts = []

    def add(kind, a, text):
        alerts.append({"type": kind, "ticker": a["ticker"] if a else None,
                       "name": a["name"] if a else None, "text": text})

    total = 0.0
    values = {}
    for a in plan["assets"]:
        t = a["ticker"]
        if t in hold and t in items:
            v = hold[t]["inv"] / hold[t]["avg"] * items[t]["price"]
            values[t] = v
            total += v

    for a in plan["assets"]:
        t = a["ticker"]
        if t not in items:
            continue
        p = items[t]["price"]
        prev = items[t].get("prev")
        if t in hold:
            x1, x2, al = levels(a, plan, hold[t]["avg"])
            if x2 and p >= x2:
                add("Vender otro 1/3", a, f"{a['name']} cerró en US$ {money(p)} (tu segundo precio de venta: US$ {money(x2)}).")
            elif x1 and p >= x1:
                add("Vender 1/3", a, f"{a['name']} cerró en US$ {money(p)} y llegó a tu precio de venta (US$ {money(x1)}). Tomá ganancias de un tercio.")
            elif al and p <= al:
                add("Revisar", a, f"{a['name']} cerró en US$ {money(p)}, debajo de tu alarma (US$ {money(al)}). Fijate si cayó todo el mercado o fue una noticia propia.")
        if p <= a["opp"]:
            add("Oportunidad", a, f"{a['name']} cerró en US$ {money(p)}, debajo de US$ {money(a['opp'])}: en la próxima compra, tramo completo.")
        if prev:
            d = p / prev - 1
            if abs(d) >= plan.get("big_move", 0.05):
                add("Subida fuerte" if d > 0 else "Caída fuerte", a, f"{a['name']} {'subió' if d > 0 else 'cayó'} {'+' if d > 0 else '−'}{money(abs(d)*100, 1)}% en el día (US$ {money(p)}).")

    # Mientras se arma la cartera, el peso se mide contra el monto total del plan
    monto = float((holdings or {}).get("monto") or plan.get("monto") or 0)
    denom = max(total, monto)
    if total > 0:
        over = plan["rebalance"]["over"]
        for a in plan["assets"]:
            t = a["ticker"]
            if t not in values:
                continue
            w, tw = values[t] / denom, a["weight"] / 100
            if w > over * tw:
                add("Rebalancear", a, f"{a['name']} pesa {money(w*100, 1)}% y su objetivo es {a['weight']}%: vendé aprox. US$ {money(values[t] - tw*denom, 0)}.")

    tomorrow = (today + dt.timedelta(days=1)).isoformat()
    for d in plan["dates"]:
        if d["date"] == tomorrow:
            what = "Micron" if d.get("only") else f"tramo {d['tranche'] + 1}"
            add("Compra mañana", None, f"Mañana ({d['label']}) toca comprar: {what}. Revisá la página antes de operar.")
    return alerts


def alerts_markdown(alerts, as_of):
    lines = [f"Alertas al cierre del {as_of}:", ""]
    lines += [f"- **{x['type']}**: {x['text']}" for x in alerts]
    lines += ["", "Abrí la página para ver el detalle. No es asesoramiento financiero."]
    return "\n".join(lines) + "\n"


def set_output(**kw):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        print(kw)
        return
    with open(path, "a", encoding="utf-8") as f:
        for k, v in kw.items():
            f.write(f"{k}={v}\n")


def main():
    plan = load("plan.json")
    old = load("prices.json", {"items": {}})
    holdings = load("holdings.json", {"items": {}})
    tickers = [a["ticker"] for a in plan["assets"]]

    closes = fetch_closes(tickers)
    if not closes:
        print("No se pudieron bajar precios: no se modifica nada.", file=sys.stderr)
        sys.exit(1)

    new = update_prices(plan, old, closes)
    if new["stale"]:
        print("Sin precio nuevo para:", ", ".join(new["stale"]), file=sys.stderr)
    if new["asOf"] == old.get("asOf") and not new["stale"]:
        print(f"Sin cierre nuevo (último: {new['asOf']}). Mercado cerrado o datos sin cambios.")
        set_output(has_alerts="false", as_of=new["asOf"])
        return

    save("prices.json", new)
    today = dt.datetime.now(ART).date()
    alerts = compute_alerts(plan, new, holdings, today)
    save("alerts.json", {"asOf": new["asOf"], "items": alerts})
    (ROOT / "alerts.md").write_text(alerts_markdown(alerts, new["asOf"]), encoding="utf-8")
    print(f"Precios al {new['asOf']}. Alertas: {len(alerts)}")
    for x in alerts:
        print(f"- {x['type']}: {x['text']}")
    set_output(has_alerts="true" if alerts else "false", as_of=new["asOf"])


if __name__ == "__main__":
    main()
