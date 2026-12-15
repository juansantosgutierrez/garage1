import streamlit as st
import pandas as pd
import altair as alt
from datetime import datetime
from zoneinfo import ZoneInfo

# 🎨 Configuración de pantalla
st.set_page_config(page_title="Control Garage", layout="wide")

# --- 🔗 CONFIGURACIÓN DE TU GOOGLE SHEET ---
SHEET_ID = "1yZLTEH1mPvEnrmLVYZfu7nvp9jW_mMK26MPIolHDx9U"
GID = "0"  # Si los datos están en otra pestaña, cambia este número por el gid= de la URL
URL_CSV = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={GID}"

def obtener_hora_chile():
    return datetime.now(ZoneInfo("America/Santiago"))

# --- 🧹 LIMPIEZA DE MONTOS (Evita errores si AppSheet guarda "$15.000" o vacío) ---
def limpiar_monto(valor):
    if pd.isna(valor):
        return 0
    texto = str(valor).replace("$", "").replace(".", "").replace(",", "").strip()
    try:
        return int(float(texto))
    except:
        return 0

# --- 📥 CARGA DE DATOS EN TIEMPO REAL ---
@st.cache_data(ttl=15)
def cargar_datos_garage():
    df = pd.read_csv(URL_CSV)
    # Limpiar espacios extra en los nombres de columnas por si acaso
    df.columns = df.columns.str.strip()
    
    # Convertir fechas (formato chileno DD/MM/AAAA)
    for col in ["FECHA HORA ENTRADA", "FECHA HORA SALIDA"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], dayfirst=True, errors="coerce")
            
    # Limpiar columna de dinero
    if "TOTAL COBRADO" in df.columns:
        df["MONTO_NUM"] = df["TOTAL COBRADO"].apply(limpiar_monto)
    else:
        df["MONTO_NUM"] = 0
        
    # Estandarizar texto de estado y patente
    if "ESTADO" in df.columns:
        df["ESTADO"] = df["ESTADO"].fillna("").astype(str).str.strip().str.upper()
    if "PATENTE" in df.columns:
        df["PATENTE"] = df["PATENTE"].fillna("").astype(str).str.strip().str.upper()
    if "NOMBRE" in df.columns:
        df["NOMBRE"] = df["NOMBRE"].fillna("").astype(str).str.strip()
        
    return df

# --- ENCABEZADO Y BOTÓN DE ACTUALIZACIÓN INMEDIATA ---
c_tit, c_btn = st.columns([3, 1])
c_tit.title("🚛 Panel de Control - Garage")
if c_btn.button("🔄 ACTUALIZAR AHORA", type="primary", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

try:
    df = cargar_datos_garage()
except Exception as e:
    st.error("No se pudo leer el Google Sheet. Revisa que el SHEET_ID esté bien pegado y que la planilla esté compartida como 'Cualquier persona con el enlace (Lector)'.")
    st.stop()

# --- 📅 FILTRO DE FECHA (Por defecto: Hoy) ---
hoy = obtener_hora_chile().date()
modo_filtro = st.radio("Ver recaudación por:", ["Día específico", "Rango de fechas"], horizontal=True)

if modo_filtro == "Día específico":
    fecha_sel = st.date_input("📅 Selecciona el día", hoy)
    f_inicio, f_fin = fecha_sel, fecha_sel
else:
    rango = st.date_input("📅 Selecciona inicio y fin", [hoy, hoy])
    if len(rango) == 2:
        f_inicio, f_fin = rango[0], rango[1]
    else:
        f_inicio, f_fin = rango[0], rango[0]

# --- CÁLCULOS PRINCIPALES ---
# 1. Camiones que salieron/cobraron en la fecha elegida (por FECHA HORA SALIDA; si no hay, usa ENTRADA)
df["FECHA_COBRO"] = df["FECHA HORA SALIDA"].fillna(df["FECHA HORA ENTRADA"]).dt.date
df_cobros = df[(df["FECHA_COBRO"] >= f_inicio) & (df["FECHA_COBRO"] <= f_fin) & (df["MONTO_NUM"] > 0)].copy()

# 2. Camiones actualmente adentro (sin fecha de salida o estado distinto a SALIO/PAGADO/FINALIZADO)
df_adentro = df[df["FECHA HORA SALIDA"].isna()].copy()

total_plata = df_cobros["MONTO_NUM"].sum()
cant_cobros = len(df_cobros)
cant_adentro = len(df_adentro)

# --- 💰 MÉTRICAS PRINCIPALES ---
st.divider()
m1, m2, m3 = st.columns(3)
m1.metric("💰 PLATA EXACTA", f"${int(total_plata):,}".replace(",", "."))
m2.metric("✅ CAMIONES COBRADOS", cant_cobros)
m3.metric("🚛 ADENTRO AHORA", cant_adentro)
st.divider()

# --- PESTAÑAS ORDENADAS PARA CELULAR ---
t1, t2, t3, t4 = st.tabs(["💰 Cobros del Periodo", "🚛 Adentro Ahora", "🔍 Buscador", "📊 Gráfico"])

with t1:
    st.subheader(f"Detalle de Cobros ({f_inicio.strftime('%d/%m/%Y')} al {f_fin.strftime('%d/%m/%Y')})")
    if not df_cobros.empty:
        df_mostrar = df_cobros.sort_values(by="FECHA HORA SALIDA", ascending=False).copy()
        df_mostrar["COBRADO"] = df_mostrar["MONTO_NUM"].apply(lambda x: f"${int(x):,}".replace(",", "."))
        cols_ver = [c for c in ["PATENTE", "NOMBRE", "FECHA HORA ENTRADA", "FECHA HORA SALIDA", "ESTADO", "COBRADO"] if c in df_mostrar.columns]
        st.dataframe(df_mostrar[cols_ver], use_container_width=True, hide_index=True)
    else:
        st.info("No hay cobros registrados en esta fecha.")

with t2:
    st.subheader(f"Camiones actualmente en el garage ({cant_adentro})")
    if not df_adentro.empty:
        df_ad_mostrar = df_adentro.sort_values(by="FECHA HORA ENTRADA", ascending=False)
        cols_ad = [c for c in ["PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA ENTRADA", "ESTADO"] if c in df_ad_mostrar.columns]
        st.dataframe(df_ad_mostrar[cols_ad], use_container_width=True, hide_index=True)
    else:
        st.success("No hay camiones pendientes de salida.")

with t3:
    st.subheader("🔍 Buscar en todo el historial")
    busqueda = st.text_input("Escribe Patente o Nombre del chofer:").strip().upper()
    if busqueda:
        filtro = df["PATENTE"].str.contains(busqueda, na=False) | df["NOMBRE"].str.upper().str.contains(busqueda, na=False)
        res = df[filtro].sort_values(by="FECHA HORA ENTRADA", ascending=False).copy()
        if not res.empty:
            res["COBRADO"] = res["MONTO_NUM"].apply(lambda x: f"${int(x):,}".replace(",", "."))
            st.write(f"Se encontraron **{len(res)}** registros:")
            cols_bus = [c for c in ["PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA ENTRADA", "FECHA HORA SALIDA", "ESTADO", "COBRADO"] if c in res.columns]
            st.dataframe(res[cols_bus], use_container_width=True, hide_index=True)
        else:
            st.warning("No se encontraron coincidencias.")

with t4:
    st.subheader("Ingresos por día (Últimos 14 días con movimiento)")
    df_con_plata = df[df["MONTO_NUM"] > 0].copy()
    if not df_con_plata.empty:
        diario = df_con_plata.groupby("FECHA_COBRO")["MONTO_NUM"].sum().reset_index()
        diario = diario.sort_values("FECHA_COBRO").tail(14)
        diario["DIA"] = pd.to_datetime(diario["FECHA_COBRO"]).dt.strftime("%d/%m")
        
        grafico = alt.Chart(diario).mark_bar(color="#1f77b4", cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=alt.X("DIA", sort=None, title="Fecha"),
            y=alt.Y("MONTO_NUM", title="Total ($)"),
            tooltip=["DIA", alt.Tooltip("MONTO_NUM", format="$,.0f", title="Recaudado")]
        ).properties(height=300)
        st.altair_chart(grafico, use_container_width=True)
    else:
        st.info("Aún no hay suficientes datos con monto cobrado para graficar.")
