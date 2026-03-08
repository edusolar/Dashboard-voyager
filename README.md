# Voyager MQTT Dashboard

Dashboard web moderno para estacion Voyager con:
- Conexion a broker MQTT.
- Almacenamiento local en SQLite.
- UI configurable de fondo oscuro.
- Graficas de radiacion solar, temperatura, humedad relativa y presion atmosferica.

## Variables Voyager soportadas
Basado en `Lilygo_SIM7000G_Voyager_V3_2026_03_06`:
- `dhtTemp`
- `dhtHr`
- `apogRad`
- `bmpPres`

## Requisitos
- Python 3.10+

## Instalacion
```bash
cd "/Users/eduardosoto/Desktop/Dashboard voyager"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Ejecucion
```bash
python app.py
```

Abrir en navegador:
- http://localhost:5000

## Configuracion recomendada
Desde la seccion **Configuracion** del dashboard:
- `Broker host`: `voyager.cloud.shiftr.io`
- `Broker port`: `1883`
- `Usuario MQTT`: `voyager`
- `Password MQTT`: credencial de tu cuenta/broker
- `User ID Voyager`: IMEI o userId configurado en la estacion
- `Base topic DATA`: `/DATA`
- `Topic pattern`: opcional (si se deja vacio, usa patron automatico)

Patrones de topico usados por Voyager:
- `/<userId>/DATA/<variable>`

Ejemplos:
- `/123456789012345/DATA/apogRad`
- `/123456789012345/DATA/dhtTemp`

## Base de datos
Archivo local:
- `voyager_dashboard.db`

Tabla principal:
- `measurements(ts, topic, user_id, category, variable, value, unit)`

## Sincronizacion entre computadores (Git facil)
Esta guia sirve para trabajar en dos notebooks/computadores y mantener el codigo sincronizado.

### 1) Preparar GitHub (solo una vez)
1. En GitHub crea un repositorio vacio (sin README), por ejemplo: `voyager-dashboard`.
2. Copia la URL del repo, algo como:
   - HTTPS: `https://github.com/TU_USUARIO/voyager-dashboard.git`
   - SSH: `git@github.com:TU_USUARIO/voyager-dashboard.git`

### 2) Subir este proyecto (equipo actual)
Desde esta carpeta:
```bash
cd "/Users/eduardosoto/Desktop/Dashboard voyager"
git add .
git commit -m "Inicial dashboard voyager"
git branch -M main
git remote add origin <URL_DE_TU_REPO>
git push -u origin main
```

Notas:
- El archivo `voyager_dashboard.db` NO se sube (queda local en cada equipo).
- Tampoco se sube `.venv`.

### 3) Bajar el proyecto en el segundo equipo
```bash
git clone <URL_DE_TU_REPO>
cd voyager-dashboard
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

### 4) Rutina diaria (muy simple)
Antes de empezar a trabajar en cualquier equipo:
```bash
git pull
```

Cuando termines cambios:
```bash
git add .
git commit -m "Describe lo que cambiaste"
git push
```

### 5) Si aparece conflicto
1. Ejecuta `git pull`.
2. Abre los archivos con conflicto, corrige manualmente.
3. Luego:
```bash
git add .
git commit -m "Resuelve conflictos"
git push
```

### 6) Recomendacion para tu base de datos
Como `voyager_dashboard.db` es local, cada equipo tendra su propia base.
Si quieres migrar datos de un equipo a otro:
1. Copia manualmente el archivo `voyager_dashboard.db`.
2. Pegalo en la carpeta del proyecto del otro equipo (con la app detenida).
