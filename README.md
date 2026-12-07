# hyrox-monitor

Vigila los boletos de HYROX Guadalajara (Men Open, sabado 20 y viernes 19 de marzo 2027)
y manda una notificacion push por ntfy cuando dejan de estar SOLD OUT. No compra nada.

Requiere el secreto `NTFY_TOPIC` en Settings -> Secrets and variables -> Actions.
Corre cada 10 minutos con GitHub Actions. Prueba manual: Actions -> HYROX monitor -> Run workflow -> test.
