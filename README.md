# Cartera 2027

Página para seguir la cartera 2027: precios de cierre de cada día, subas y bajas, próxima compra, precios de venta y alertas de rebalanceo. Se actualiza sola cada día hábil con GitHub Actions y avisa con un *issue* cuando hay algo para hacer.

> No es asesoramiento financiero.

## Qué hay en el repo

| Archivo | Para qué sirve |
|---|---|
| `index.html` | La página (se publica con GitHub Pages). |
| `data/plan.json` | El plan: activos, pesos, tramos, fechas de compra, precios de entrada, objetivos y reglas de venta. Es la única fuente de esos números: la página y el script leen de acá. |
| `data/prices.json` | Precios de cierre. Lo actualiza el script todos los días hábiles. |
| `data/holdings.json` | Tus posiciones: dólares invertidos y precio promedio por activo. Lo completás vos (o Claude). |
| `data/alerts.json` | Las alertas del último cierre. |
| `scripts/update_prices.py` | Baja los cierres de Yahoo Finance (con `yfinance`), actualiza los precios y calcula las alertas. |
| `.github/workflows/actualizar-precios.yml` | Corre el script de lunes a viernes a las 19:15 (hora argentina), guarda los precios y abre un issue si hay alertas. |

## Puesta en marcha (una sola vez)

1. **Subí los archivos** a un repo nuevo en GitHub, respetando las carpetas (incluida `.github/workflows`).
2. **Publicá la página:** *Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main` / `(root)` → Save*. En un par de minutos queda en `https://grupovoltum.github.io/lautaroreggiani/`.
3. **Permitile a la tarea escribir en el repo:** *Settings → Actions → General → Workflow permissions → Read and write permissions → Save*.
4. **Probala a mano:** pestaña *Actions → Actualizar precios → Run workflow*. Si termina en verde, ya quedó funcionando. Si la bolsa está cerrada, termina sin cambios (es normal).
5. **Activá las notificaciones de alertas:** botón *Watch* del repo → *Custom* → marcá *Issues* → *Apply*. Cada vez que haya alertas vas a recibir un mail o un aviso en la app de GitHub.

## Cargar tus compras

Dos opciones:

- **Desde la página:** en "Mis posiciones" completás dólares invertidos y precio promedio (de la acción en Nueva York) y tocás *Guardar en este navegador*. Eso queda solo en ese dispositivo. Para que las alertas diarias también lo usen, tocá *Copiar para el repo* y pegá el texto en `data/holdings.json` (en GitHub: abrir el archivo → lápiz → pegar → *Commit changes*).
- **Editando `data/holdings.json` directamente**, con este formato:

```json
{
 "updated": "2026-12-10",
 "items": {
  "SPY": {"inv": 1800, "avg": 728.08},
  "MU": {"inv": 400, "avg": 731.50}
 }
}
```

`inv` son los dólares invertidos en total y `avg` el precio promedio de compra en US$.

## Reglas que usa (están en `data/plan.json`)

- **Compra:** debajo de `opp` es oportunidad (tramo completo); hasta `ceil` es compra normal; arriba de `ceil`, medio tramo.
- **Venta:** calidad (Alphabet, Meta, Amazon, Nu, Vistra) vende 1/3 al llegar al objetivo de analistas. Riesgo (Micron, YPF, Credo, Palantir) vende 1/3 en el menor entre +40% y el objetivo, y otro 1/3 en +100%. PepsiCo vende 1/3 arriba de US$ 169. SPY y QQQ no tienen precio de venta.
- **Alarma de revisión:** −25% (calidad), −30% (riesgo), −15% (PepsiCo) desde tu precio promedio.
- **Rebalanceo:** si un activo pesa más de 1,5 veces su objetivo, vender la diferencia. Mientras se arma la cartera, el peso se mide contra el monto total del plan.
- **Movimiento fuerte:** ±5% en el día.

## Cosas a tener en cuenta

- Son **precios de cierre**, no en tiempo real.
- `yfinance` toma datos públicos de Yahoo Finance. Si un día deja de funcionar, la tarea falla y GitHub te avisa por mail; los precios anteriores quedan como estaban.
- Si el repo es **público**, cualquiera puede ver `data/holdings.json`. Si no querés que se vean tus montos, dejá ese archivo vacío y guardá tus posiciones solo en el navegador (las alertas de GitHub no van a incluir ventas ni rebalanceo).
- GitHub puede demorar unos minutos el horario programado.
