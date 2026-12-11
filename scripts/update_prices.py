"""Actualiza precios (NY en US$ y CEDEAR en pesos), el dólar CCL, la cartera y las alertas.

Lo corre GitHub Actions cada día hábil (ver .github/workflows/actualizar-precios.yml).
También se puede correr a mano:  python scripts/update_prices.py
"""
import datetime as dt
import json
import os
import pathlib
import statistics
import sys
import urllib.request
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HIST_LEN = 60
NY = ZoneInfo("America/New_York")
ART = ZoneInfo("America/Argentina/Buenos_Aires")


def load(name, default=None):
    p = DATA / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def pesos(x):
    s = f"{x:,.0f}"
    return "$ " + s.replace(",", ".")


def usd(x):
    s = f"{x:,.2f}"
    return "US$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


# ---------- descarga ----------

def fetch_closes(tickers, tz, close_hhmm):
    """{ticker: [(fecha, cierre), ...]} sin la rueda de hoy si todavía no cerró."""
    import yfinance as yf

    out = {}
    try:
        df = yf.download(tickers, period="6mo", interval="1d", auto_adjust=False,
                         progress=False, threads=True, group_by="column")
    except Exception as e:  # noqa: BLE001
        print("Error bajando", tickers[:3], e, file=sys.stderr)
        return out
    if df is None or df.empty:
        return out
    close = df["Close"]
    now = dt.datetime.now(tz)
    cutoff = now.replace(hour=close_hhmm[0], minute=close_hhmm[1], second=0, microsecond=0)
    for t in tickers:
        if t not in close:
            continue
        rows = [(i.date().isoformat(), round(float(v), 2)) for i, v in close[t].dropna().items()]
        # la rueda en curso se conserva: es el precio "en vivo" (con la demora de Yahoo)
        if rows:
            out[t] = rows
    return out


def ccl_dolarapi():
    try:
        req = urllib.request.Request("https://dolarapi.com/v1/dolares/contadoconliqui",
                                     headers={"User-Agent": "Mozilla/5.0 (cartera-2027)", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode())
        return float(d["venta"])
    except Exception as e:  # noqa: BLE001
        print("dolarapi no respondió:", e, file=sys.stderr)
        return None


# ---------- cálculo ----------

def build_prices(plan, old, ny, ba):
    items = dict(old.get("items", {}))
    stale, dates = [], []
    pairs = []
    for a in plan["assets"]:
        t = a["ticker"]
        rows = ny.get(t) or []
        it = dict(items.get(t, {}))
        if len(rows) >= 2:
            hist = [v for _, v in rows][-HIST_LEN:]
            it.update({"price": hist[-1], "prev": hist[-2], "date": rows[-1][0], "hist": hist})
            dates.append(rows[-1][0])
        else:
            stale.append(t)
        brows = ba.get(a["ba"]) or []
        if len(brows) >= 2:
            it.update({"ars": brows[-1][1], "ars_prev": brows[-2][1], "ars_date": brows[-1][0]})
            ny_on = dict(rows)  # cierre de NY del mismo día que el último de BYMA (feriados distintos)
            if a.get("ratio") and ny_on.get(brows[-1][0]):
                pairs.append(brows[-1][1] * a["ratio"] / ny_on[brows[-1][0]])
        items[t] = it

    ccl, src = None, None
    if len(pairs) >= 3:
        ccl, src = round(statistics.median(pairs), 2), "implícito de CEDEARs en BYMA"
    if ccl is None:
        ccl, src = ccl_dolarapi(), "dolarapi.com"
    if ccl is None:
        ccl, src = (old.get("ccl") or {}).get("value"), "último conocido"

    # ratio que falta: se deduce del precio en BYMA
    for a in plan["assets"]:
        it = items.get(a["ticker"], {})
        ratio = a.get("ratio")
        if not ratio and ccl and it.get("ars") and it.get("price"):
            ny_px = dict(ny.get(a["ticker"]) or []).get(it.get("ars_date"), it["price"])
            r = ny_px * ccl / it["ars"]
            ratio = round(r) if r >= 1.5 else round(r, 1)
        it["ratio"] = ratio
        # precio del CEDEAR en pesos: BYMA si es del mismo día; si no, NY × CCL / ratio
        if ccl and it.get("price") and ratio and not (it.get("ars") and it.get("ars_date") == it.get("date")):
            it["ars_calc"] = round(it["price"] * ccl / ratio, 2)
        else:
            it.pop("ars_calc", None)

    as_of = max(dates) if dates else old.get("asOf")
    ccl_hist = dict(old.get("ccl_hist") or {})
    if ccl and as_of:
        ccl_hist[as_of] = ccl
    ccl_hist = dict(sorted(ccl_hist.items())[-180:])
    return {
        "asOf": as_of,
        "updated": dt.datetime.now(ART).isoformat(timespec="minutes"),
        "source": "Yahoo Finance vía yfinance (NY y BYMA)",
        "ccl": {"value": ccl, "source": src, "date": as_of},
        "ccl_hist": ccl_hist,
        "stale": stale,
        "items": items,
    }


def ccl_on(prices, fecha):
    h = prices.get("ccl_hist") or {}
    if fecha in h:
        return h[fecha]
    prev = [d for d in h if d <= fecha]
    if prev:
        return h[max(prev)]
    nxt = [d for d in h if d > fecha]
    if nxt:
        return h[min(nxt)]
    return (prices.get("ccl") or {}).get("value")


def ars_price(it):
    return it.get("ars") if it.get("ars_date") == it.get("date") and it.get("ars") else it.get("ars_calc") or it.get("ars")


def build_portfolio(plan, prices, holdings):
    ccl = (prices.get("ccl") or {}).get("value")
    out, tot_inv, tot_val = {}, 0.0, 0.0
    for a in plan["assets"]:
        t = a["ticker"]
        compras = ((holdings.get("items") or {}).get(t) or {}).get("compras") or []
        it = prices["items"].get(t, {})
        ratio = it.get("ratio") or a.get("ratio")
        if not compras or not ratio:
            continue
        qty = sum(c["cantidad"] for c in compras)
        inv_ars = sum(c["ars"] for c in compras)
        inv_usd = sum(c["ars"] / ccl_on(prices, c["fecha"]) for c in compras)
        shares = qty / ratio
        px = ars_price(it)
        val_ars = qty * px if px else None
        out[t] = {
            "qty": qty, "ratio": ratio, "inv_ars": round(inv_ars, 2), "inv_usd": round(inv_usd, 2),
            "avg_usd": round(inv_usd / shares, 4), "avg_ars": round(inv_ars / qty, 2),
            "value_ars": round(val_ars, 2) if val_ars else None,
            "value_usd": round(shares * it["price"], 2) if it.get("price") else None,
            "compras": len(compras), "desde": min(c["fecha"] for c in compras),
        }
        tot_inv += inv_ars
        tot_val += val_ars or inv_ars
    return {"asOf": prices["asOf"], "ccl": ccl, "inv_ars": round(tot_inv, 2), "value_ars": round(tot_val, 2), "items": out}


def levels(a, plan, avg):
    r, rule = plan["rules"], a["rule"]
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


def compute_alerts(plan, prices, port, today):
    items, held = prices["items"], port["items"]
    ccl = (prices.get("ccl") or {}).get("value") or 0
    alerts = []

    def add(kind, a, text):
        alerts.append({"type": kind, "ticker": a["ticker"] if a else None, "name": a["name"] if a else None, "text": text})

    def to_ars(a, x):
        r = items.get(a["ticker"], {}).get("ratio")
        return pesos(x * ccl / r) if ccl and r else usd(x) + " en NY"

    for a in plan["assets"]:
        t = a["ticker"]
        it = items.get(t, {})
        p = it.get("price")
        if p is None:
            continue
        now_ars = pesos(ars_price(it)) if ars_price(it) else usd(p)
        if t in held:
            x1, x2, al = levels(a, plan, held[t]["avg_usd"])
            if x2 and p >= x2:
                add("Vender otro 1/3", a, f"{a['name']} cotiza en {now_ars} y llegó a tu segundo precio de venta ({to_ars(a, x2)}).")
            elif x1 and p >= x1:
                add("Vender 1/3", a, f"{a['name']} cotiza en {now_ars} y llegó a tu precio de venta ({to_ars(a, x1)}). Tomá ganancias de un tercio.")
            elif al and p <= al:
                add("Revisar", a, f"{a['name']} cotiza en {now_ars}, debajo de tu alarma ({to_ars(a, al)}). Fijate si cayó todo el mercado o fue una noticia propia.")
        if p <= a["opp"]:
            add("Oportunidad", a, f"{a['name']} cotiza en {now_ars}, debajo de {to_ars(a, a['opp'])}: en la próxima compra, tramo completo.")
        prev = it.get("prev")
        if prev:
            d = p / prev - 1
            if abs(d) >= plan.get("big_move", 0.05):
                pct = str(round(abs(d) * 100, 1)).replace(".", ",")
                add("Subida fuerte" if d > 0 else "Caída fuerte", a,
                    f"{a['name']} {'subió' if d > 0 else 'cayó'} {'+' if d > 0 else '−'}{pct}% en el día ({now_ars}).")

    denom = max(port["value_ars"], float(plan.get("monto_ars") or 0))
    if denom > 0:
        over = plan["rebalance"]["over"]
        for a in plan["assets"]:
            h = held.get(a["ticker"])
            if not h or not h.get("value_ars"):
                continue
            w, tw = h["value_ars"] / denom, a["weight"] / 100
            if w > over * tw:
                add("Rebalancear", a, f"{a['name']} pesa {str(round(w*100, 1)).replace('.', ',')}% y su objetivo es {a['weight']}%: vendé aprox. {pesos(h['value_ars'] - tw*denom)}.")

    tomorrow = (today + dt.timedelta(days=1)).isoformat()
    for d in plan["dates"]:
        if d["date"] == tomorrow:
            what = "Micron" if d.get("only") else f"tramo {d['tranche'] + 1}"
            add("Compra mañana", None, f"Mañana ({d['label']}) toca comprar: {what}. Revisá la página antes de operar.")
    return alerts


def alerts_markdown(alerts, as_of, ccl):
    lines = [f"Alertas al cierre del {as_of} (CCL {pesos(ccl) if ccl else '—'}):", ""]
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
    prev_alerts = load("alerts.json", {})

    ny = fetch_closes([a["ticker"] for a in plan["assets"]], NY, (16, 20))
    if not ny:
        print("No se pudieron bajar precios de NY: no se modifica nada.", file=sys.stderr)
        sys.exit(1)
    ba = fetch_closes([a["ba"] for a in plan["assets"]], ART, (17, 15))
    print("Precios BYMA encontrados:", ", ".join(sorted(ba)) or "ninguno")

    prices = build_prices(plan, old, ny, ba)
    port = build_portfolio(plan, prices, holdings)
    save("prices.json", prices)
    save("portfolio.json", port)
    print(f"Cierre {prices['asOf']} · CCL {prices['ccl']}")

    today = dt.datetime.now(ART).date()
    alerts = compute_alerts(plan, prices, port, today)
    # no repetir: dentro del mismo día solo se avisa lo que todavía no se avisó
    keyf = lambda x: f"{x['type']}|{x['ticker']}"
    sent = set(prev_alerts.get("sent", [])) if prev_alerts.get("asOf") == prices["asOf"] else set()
    nuevas = [x for x in alerts if keyf(x) not in sent]
    save("alerts.json", {"asOf": prices["asOf"], "items": alerts, "sent": sorted(sent | {keyf(x) for x in alerts})})
    print(f"Alertas: {len(alerts)} ({len(nuevas)} nuevas)")
    for x in nuevas:
        print(f"- {x['type']}: {x['text']}")
    if nuevas:
        (ROOT / "alerts.md").write_text(alerts_markdown(nuevas, prices["asOf"], prices["ccl"]["value"]), encoding="utf-8")
    set_output(has_alerts="true" if nuevas else "false", as_of=prices["asOf"])


if __name__ == "__main__":
    main()
