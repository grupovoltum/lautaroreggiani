# Cartera 2027

Página para seguir la cartera 2027 en pesos: precio de cada CEDEAR, subas y bajas, próxima compra, resultado de tus compras, precios de venta y alertas de rebalanceo. Se actualiza sola cada día hábil con GitHub Actions y avisa con un *issue* cuando hay algo para hacer.

> No es asesoramiento financiero.

## Qué hay en el repo

| Archivo | Para qué sirve |
|---|---|
| `index.html` | La página (se publica con GitHub Pages). |
| `data/plan.json` | El plan: activos, pesos, tramos, fechas de compra, precios de entrada, objetivos y reglas de venta. Es la única fuente de esos números: la página y el script leen de acá. |
| `data/prices.json` | Precios de cierre en NY (US$), de cada CEDEAR en BYMA (pesos) y el dólar CCL. Lo actualiza el script todos los días hábiles. |
| `data/portfolio.json` | Tu cartera valuada en pesos (cantidad, invertido, valor hoy, precio promedio). Lo calcula el script. |
| `data/holdings.json` | Tus compras: fecha, cantidad de CEDEARs y pesos pagados. Lo completa Claude con la captura del broker (o vos). |
| `data/alerts.json` | Las alertas del último cierre. |
| `scripts/update_prices.py` | Baja los cierres de Yahoo Finance (con `yfinance`), actualiza los precios y calcula las alertas. |
| `.github/workflows/actualizar-precios.yml` | Corre el script cada hora de lunes a viernes (11:05 a 19:05, hora argentina), guarda los precios y abre un issue solo con las alertas nuevas del día. |

## Puesta en marcha (una sola vez)

1. **Subí los archivos** a un repo nuevo en GitHub, respetando las carpetas (incluida `.github/workflows`).
2. **Publicá la página:** *Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main` / `(root)` → Save*. En un par de minutos queda en `https://grupovoltum.github.io/lautaroreggiani/`.
3. **Permitile a la tarea escribir en el repo:** *Settings → Actions → General → Workflow permissions → Read and write permissions → Save*.
4. **Probala a mano:** pestaña *Actions → Actualizar precios → Run workflow*. Si termina en verde, ya quedó funcionando. Si la bolsa está cerrada, termina sin cambios (es normal).
5. **Activá las notificaciones de alertas:** botón *Watch* del repo → *Custom* → marcá *Issues* → *Apply*. Cada vez que haya alertas vas a recibir un mail o un aviso en la app de GitHub.

## Cargar tus compras

Cada compra va en `data/holdings.json`, dentro de su activo:

```json
{
 "items": {
  "SPY": {"compras": [
   {"fecha": "2026-12-09", "cantidad": 118, "ars": 2504863.29}
  ]}
 }
}
```

`cantidad` es la cantidad de CEDEARs (para YPF, acciones YPFD) y `ars` lo que pagaste en pesos. Si comprás más del mismo activo, se agrega otra línea en `compras`. El precio promedio en dólares se calcula solo con el CCL de cada fecha.

## Reglas que usa (están en `data/plan.json`)

- **Moneda:** todo se muestra en pesos. Los precios de venta y las alarmas se evalúan en dólares (precio en Nueva York), para que una suba del CCL no dispare ventas falsas.
- **Compra:** debajo de `opp` es oportunidad (tramo completo); hasta `ceil` es compra normal; arriba de `ceil`, medio tramo.
- **Venta:** calidad (Alphabet, Meta, Amazon, Nu) vende 1/3 al llegar al objetivo de analistas. Riesgo (Micron, YPF, Palantir) vende 1/3 en el menor entre +40% y el objetivo, y otro 1/3 en +100%. PepsiCo vende 1/3 arriba de US$ 169. SPY y QQQ no tienen precio de venta.
- **Alarma de revisión:** −25% (calidad), −30% (riesgo), −15% (PepsiCo) desde tu precio promedio.
- **Rebalanceo:** si un activo pesa más de 1,5 veces su objetivo, vender la diferencia. Mientras se arma la cartera, el peso se mide contra el monto total del plan.
- **Movimiento fuerte:** ±5% en el día.

## Cosas a tener en cuenta

- Son **precios de cierre**, no en tiempo real. El precio en pesos sale de BYMA (Yahoo, tickers `.BA`); si un CEDEAR no tiene dato, se calcula con precio en NY × CCL ÷ ratio.
- El CCL se calcula con los CEDEARs de la cartera; si no hay datos, se usa dolarapi.com.
- Los ratios de los CEDEARs (`ratio` en `data/plan.json`) se dedujeron de tu compra del 9/12. Los que están vacíos se calculan solos.
- `yfinance` toma datos públicos de Yahoo Finance. Si un día deja de funcionar, la tarea falla y GitHub te avisa por mail; los precios anteriores quedan como estaban.
- Si el repo es **público**, cualquiera puede ver `data/holdings.json`. Si no querés que se vean tus montos, dejá ese archivo vacío y guardá tus posiciones solo en el navegador (las alertas de GitHub no van a incluir ventas ni rebalanceo).
- GitHub puede demorar unos minutos el horario programado.
