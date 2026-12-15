import streamlit as st
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
from zoneinfo import ZoneInfo
import uuid

# Configuracion general
st.set_page_config(page_title="Control de Operaciones - Garage", layout="wide")

# Estilo limpio y sobrio
st.markdown("""
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
    h1, h2, h3 { font-weight: 600; letter-spacing: -0.02em; }
    </style>
""", unsafe_allow_html=True)

# --- CONFIGURACION ---
SHEET_ID = "1yZLTEH1mPvEnrmLVYZfu7nvp9jW_mMK26MPIolHDx9U"

def ahora_chile():
    return datetime.now(ZoneInfo("America/Santiago"))

def limpiar_monto(valor):
    if pd.isna(valor) or str(valor).strip() == "":
        return 0
    texto = str(valor).replace("$", "").replace(".", "").replace(",", "").strip()
    try:
        return int(float(texto))
    except:
        return 0

def formato_pesos(valor):
    return f"${int(valor):,}".replace(",", ".")

# --- CONEXION A GOOGLE SHEETS (LECTURA Y ESCRITURA) ---
@st.cache_resource
def conectar_sheets():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_info(st.secrets["gcp_service_account"], scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(SHEET_ID)

def obtener_o_crear_hoja(sh, nombre, encabezados):
    try:
        return sh.worksheet(nombre)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=nombre, rows="1000", cols=str(len(encabezados)))
        ws.append_row(encabezados)
        return ws

@st.cache_data(ttl=15)
def cargar_todo():
    sh = conectar_sheets()
    
    # 1. Hoja principal de camiones (primera pestaña)
    ws_camiones = sh.get_worksheet(0)
    datos_cam = ws_camiones.get_all_values()
    if len(datos_cam) > 1:
        headers = [h.strip() for h in datos_cam[0]]
        df_cam = pd.DataFrame(datos_cam[1:], columns=headers)
        df_cam["FILA_SHEET"] = range(2, len(datos_cam) + 1)
    else:
        df_cam = pd.DataFrame(columns=["ID", "PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA ENTRADA", "FECHA HORA SALIDA", "ESTADO", "TOTAL COBRADO", "FILA_SHEET"])

    # Limpieza de tipos en camiones
    for col in ["FECHA HORA ENTRADA", "FECHA HORA SALIDA"]:
        if col in df_cam.columns:
            df_cam[col + "_DT"] = pd.to_datetime(df_cam[col], dayfirst=True, errors="coerce")
        else:
            df_cam[col + "_DT"] = pd.NaT

    df_cam["MONTO_NUM"] = df_cam["TOTAL COBRADO"].apply(limpiar_monto) if "TOTAL COBRADO" in df_cam.columns else 0
    df_cam["PATENTE"] = df_cam["PATENTE"].astype(str).str.strip().str.upper() if "PATENTE" in df_cam.columns else ""
    df_cam["NOMBRE"] = df_cam["NOMBRE"].astype(str).str.strip() if "NOMBRE" in df_cam.columns else ""
    df_cam["ESTADO"] = df_cam["ESTADO"].astype(str).str.strip().str.upper() if "ESTADO" in df_cam.columns else ""

    # 2. Hoja de Gastos
    ws_gastos = obtener_o_crear_hoja(sh, "GASTOS", ["ID", "FECHA", "HORA", "DESCRIPCION", "MONTO"])
    datos_gas = ws_gastos.get_all_values()
    if len(datos_gas) > 1:
        df_gas = pd.DataFrame(datos_gas[1:], columns=datos_gas[0])
        df_gas["MONTO_NUM"] = df_gas["MONTO"].apply(limpiar_monto)
        df_gas["FILA_SHEET"] = range(2, len(datos_gas) + 1)
    else:
        df_gas = pd.DataFrame(columns=["ID", "FECHA", "HORA", "DESCRIPCION", "MONTO", "MONTO_NUM", "FILA_SHEET"])

    # 3. Hoja de Cierres de Caja
    ws_cierres = obtener_o_crear_hoja(sh, "CIERRES", ["FECHA", "HORA_CIERRE", "INGRESO_AL_CIERRE", "GASTO_AL_CIERRE", "NETO_AL_CIERRE"])
    datos_cie = ws_cierres.get_all_values()
    if len(datos_cie) > 1:
        df_cie = pd.DataFrame(datos_cie[1:], columns=datos_cie[0])
    else:
        df_cie = pd.DataFrame(columns=["FECHA", "HORA_CIERRE", "INGRESO_AL_CIERRE", "GASTO_AL_CIERRE", "NETO_AL_CIERRE"])

    return df_cam, df_gas, df_cie

# --- ENCABEZADO ---
col_tit, col_act = st.columns([4, 1])
col_tit.title("Control de Operaciones - Garage")
if col_act.button("Actualizar datos", type="primary", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

try:
    df_cam, df_gas, df_cie = cargar_todo()
except Exception as e:
    st.error(f"Error de conexion con Google Sheets: {e}")
    st.stop()

# --- SELECTOR DE FECHA UNICA ---
hoy = ahora_chile().date()
fecha_sel = st.date_input("Fecha de consulta", hoy)
fecha_str = fecha_sel.strftime("%Y-%m-%d")

# --- CALCULOS DEL DIA SELECCIONADO ---
df_cam["FECHA_COBRO"] = df_cam["FECHA HORA SALIDA_DT"].fillna(df_cam["FECHA HORA ENTRADA_DT"]).dt.date

# Movimientos del dia
entraron_dia = df_cam[df_cam["FECHA HORA ENTRADA_DT"].dt.date == fecha_sel].copy()
salieron_dia = df_cam[df_cam["FECHA HORA SALIDA_DT"].dt.date == fecha_sel].copy()
quedaron_dia = entraron_dia[
    entraron_dia["FECHA HORA SALIDA_DT"].isna() | (entraron_dia["FECHA HORA SALIDA_DT"].dt.date > fecha_sel)
].copy()

cobros_dia = df_cam[(df_cam["FECHA_COBRO"] == fecha_sel) & (df_cam["MONTO_NUM"] > 0)].copy()
gastos_dia = df_gas[df_gas["FECHA"] == fecha_str].copy()

total_ingresos_dia = cobros_dia["MONTO_NUM"].sum()
total_gastos_dia = gastos_dia["MONTO_NUM"].sum() if not gastos_dia.empty else 0
neto_dia = total_ingresos_dia - total_gastos_dia

# --- LOGICA DE CIERRE DE CAJA ---
cierre_hoy = df_cie[df_cie["FECHA"] == fecha_str]
caja_cerrada = not cierre_hoy.empty

ingreso_antes_cierre = total_ingresos_dia
ingreso_despues_cierre = 0
hora_cierre_str = ""

if caja_cerrada:
    ultimo_cierre = cierre_hoy.iloc[-1]
    hora_cierre_str = ultimo_cierre["HORA_CIERRE"]
    dt_cierre = pd.to_datetime(f"{fecha_str} {hora_cierre_str}", errors="coerce")
    
    if pd.notna(dt_cierre):
        # Compara la fecha/hora de salida (o entrada si no tiene salida) contra la hora del cierre
        dt_mov = cobros_dia["FECHA HORA SALIDA_DT"].fillna(cobros_dia["FECHA HORA ENTRADA_DT"])
        ingreso_antes_cierre = cobros_dia[dt_mov <= dt_cierre]["MONTO_NUM"].sum()
        ingreso_despues_cierre = cobros_dia[dt_mov > dt_cierre]["MONTO_NUM"].sum()

# --- PANEL DE METRICAS PRINCIPALES ---
st.divider()
m1, m2, m3, m4 = st.columns(4)
m1.metric("Ingresos totales del dia", formato_pesos(total_ingresos_dia))
m2.metric("Gastos del dia", formato_pesos(total_gastos_dia))
m3.metric("Neto en caja", formato_pesos(neto_dia))
m4.metric("Entraron / Salieron / Quedaron", f"{len(entraron_dia)} / {len(salieron_dia)} / {len(quedaron_dia)}")

# Bloque de Cierre de Caja
if caja_cerrada:
    st.info(
        f"Caja cerrada a las {hora_cierre_str} hrs. "
        f"Ingresos hasta el cierre: {formato_pesos(ingreso_antes_cierre)} | "
        f"Ingresos posteriores al cierre: {formato_pesos(ingreso_despues_cierre)}"
    )
else:
    col_c1, col_c2 = st.columns([3, 1])
    col_c1.caption("La caja de esta fecha aun se encuentra abierta.")
    if col_c2.button("Cerrar caja del dia", use_container_width=True):
        sh = conectar_sheets()
        ws_cierres = obtener_o_crear_hoja(sh, "CIERRES", ["FECHA", "HORA_CIERRE", "INGRESO_AL_CIERRE", "GASTO_AL_CIERRE", "NETO_AL_CIERRE"])
        hora_actual = ahora_chile().strftime("%H:%M:%S")
        ws_cierres.append_row([fecha_str, hora_actual, int(total_ingresos_dia), int(total_gastos_dia), int(neto_dia)])
        st.cache_data.clear()
        st.rerun()

st.divider()

# --- PESTAÑAS DE GESTION ---
t_dia, t_edit, t_gastos, t_deudas, t_univ = st.tabs([
    "Movimientos del Dia",
    "Editar / Eliminar",
    "Gastos",
    "Tramos de Deuda",
    "Buscador Universal"
])

# 1. MOVIMIENTOS DEL DIA + BUSCADOR DEL DIA
with t_dia:
    busq_dia = st.text_input("Buscar solo en esta fecha (Patente o Nombre):", key="busq_dia").strip().upper()
    
    def filtrar_texto(dataframe, texto):
        if not texto or dataframe.empty:
            return dataframe
        mask = dataframe["PATENTE"].str.contains(texto, na=False) | dataframe["NOMBRE"].str.upper().str.contains(texto, na=False)
        return dataframe[mask]

    sub1, sub2, sub3 = st.tabs([
        f"Salieron ({len(salieron_dia)})",
        f"Entraron ({len(entraron_dia)})",
        f"Se quedaron hoy ({len(quedaron_dia)})"
    ])
    
    cols_vista = [c for c in ["ID", "PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA ENTRADA", "FECHA HORA SALIDA", "ESTADO", "TOTAL COBRADO"] if c in df_cam.columns]
    
    with sub1:
        df_v = filtrar_texto(salieron_dia, busq_dia)
        if not df_v.empty:
            st.dataframe(df_v[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.write("Sin salidas registradas para este filtro.")

    with sub2:
        df_v = filtrar_texto(entraron_dia, busq_dia)
        if not df_v.empty:
            st.dataframe(df_v[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.write("Sin entradas registradas para este filtro.")

    with sub3:
        df_v = filtrar_texto(quedaron_dia, busq_dia)
        if not df_v.empty:
            st.dataframe(df_v[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.write("Todos los camiones que entraron hoy ya registran salida.")

# 2. EDITAR / ELIMINAR REGISTRO EN GOOGLE SHEETS
with t_edit:
    st.subheader("Modificar o eliminar registro")
    filtro_ed = st.text_input("Filtrar por Patente o ID para editar:", key="filtro_ed").strip().upper()
    
    df_ed = df_cam.copy()
    if filtro_ed:
        df_ed = df_ed[df_ed["PATENTE"].str.contains(filtro_ed, na=False) | df_ed["ID"].astype(str).str.contains(filtro_ed, na=False)]
    
    # Mostrar ultimos 50 registros si no hay filtro para no saturar el selector
    df_ed = df_ed.tail(50).iloc[::-1]
    
    if not df_ed.empty:
        opciones = {
            f"Fila {r['FILA_SHEET']} | {r['PATENTE']} | {r['NOMBRE']} | Ent: {r['FECHA HORA ENTRADA']} | {formato_pesos(r['MONTO_NUM'])}": r["FILA_SHEET"]
            for _, r in df_ed.iterrows()
        }
        sel_label = st.selectbox("Selecciona el registro:", list(opciones.keys()))
        fila_num = opciones[sel_label]
        reg = df_cam[df_cam["FILA_SHEET"] == fila_num].iloc[0]
        
        with st.form("form_editar"):
            c1, c2 = st.columns(2)
            nuevo_monto = c1.number_input("Total cobrado ($)", min_value=0, step=1000, value=int(reg["MONTO_NUM"]))
            nuevo_estado = c2.text_input("Estado", value=str(reg["ESTADO"]))
            
            c3, c4 = st.columns(2)
            nueva_entrada = c3.text_input("Fecha Hora Entrada", value=str(reg["FECHA HORA ENTRADA"]))
            nueva_salida = c4.text_input("Fecha Hora Salida", value=str(reg["FECHA HORA SALIDA"]))
            
            if st.form_submit_button("Guardar cambios", type="primary"):
                sh = conectar_sheets()
                ws = sh.get_worksheet(0)
                headers = [h.strip() for h in ws.row_values(1)]
                
                actualizaciones = {
                    "TOTAL COBRADO": nuevo_monto,
                    "ESTADO": nuevo_estado.strip().upper(),
                    "FECHA HORA ENTRADA": nueva_entrada.strip(),
                    "FECHA HORA SALIDA": nueva_salida.strip()
                }
                for col_name, val in actualizaciones.items():
                    if col_name in headers:
                        col_idx = headers.index(col_name) + 1
                        ws.update_cell(fila_num, col_idx, val)
                
                st.cache_data.clear()
                st.success("Registro actualizado correctamente en Google Sheets.")
                st.rerun()
        
        st.divider()
        confirmar_del = st.checkbox(f"Confirmar eliminacion permanente de la fila {fila_num} ({reg['PATENTE']})")
        if st.button("Eliminar registro", disabled=not confirmar_del):
            sh = conectar_sheets()
            ws = sh.get_worksheet(0)
            ws.delete_rows(fila_num)
            st.cache_data.clear()
            st.success("Registro eliminado.")
            st.rerun()
    else:
        st.write("No se encontraron registros.")

# 3. GASTOS Y COMPRAS CON CAJA
with t_gastos:
    st.subheader(f"Registro de gastos - {fecha_sel.strftime('%d/%m/%Y')}")
    with st.form("form_gastos", clear_on_submit=True):
        cg1, cg2 = st.columns([3, 1])
        desc_gasto = cg1.text_input("Detalle de la compra o gasto")
        monto_gasto = cg2.number_input("Monto ($)", min_value=0, step=500, value=None)
        if st.form_submit_button("Registrar gasto", type="primary"):
            if desc_gasto and monto_gasto and monto_gasto > 0:
                sh = conectar_sheets()
                ws_g = obtener_o_crear_hoja(sh, "GASTOS", ["ID", "FECHA", "HORA", "DESCRIPCION", "MONTO"])
                ws_g.append_row([
                    str(uuid.uuid4())[:8],
                    fecha_str,
                    ahora_chile().strftime("%H:%M"),
                    desc_gasto.strip(),
                    int(monto_gasto)
                ])
                st.cache_data.clear()
                st.rerun()
            else:
                st.warning("Ingresa descripcion y un monto mayor a 0.")
                
    if not gastos_dia.empty:
        gastos_mostrar = gastos_dia[["HORA", "DESCRIPCION", "MONTO_NUM"]].copy()
        gastos_mostrar["MONTO"] = gastos_mostrar["MONTO_NUM"].apply(formato_pesos)
        st.dataframe(gastos_mostrar[["HORA", "DESCRIPCION", "MONTO"]], use_container_width=True, hide_index=True)
    else:
        st.write("No hay gastos registrados en esta fecha.")

# 4. TRAMOS DE DEUDA (10k-50k, 50k-100k, +100k)
with t_deudas:
    st.subheader("Cuentas pendientes por tramo")
    solo_pendientes = st.checkbox("Mostrar solo camiones adentro o sin pago finalizado", value=True)
    
    df_d = df_cam.copy()
    if solo_pendientes:
        df_d = df_d[df_d["FECHA HORA SALIDA_DT"].isna() | (~df_d["ESTADO"].isin(["PAGADO", "SALIO", "FINALIZADO", "COMPLETADO"]))]
        
    tramo_1 = df_d[(df_d["MONTO_NUM"] >= 10000) & (df_d["MONTO_NUM"] <= 50000)]
    tramo_2 = df_d[(df_d["MONTO_NUM"] > 50000) & (df_d["MONTO_NUM"] <= 100000)]
    tramo_3 = df_d[df_d["MONTO_NUM"] > 100000]
    
    td1, td2, td3 = st.columns(3)
    td1.metric("Entre $10.000 y $50.000", f"{len(tramo_1)} camiones", formato_pesos(tramo_1["MONTO_NUM"].sum()))
    td2.metric("Entre $50.001 y $100.000", f"{len(tramo_2)} camiones", formato_pesos(tramo_2["MONTO_NUM"].sum()))
    td3.metric("Mas de $100.000", f"{len(tramo_3)} camiones", formato_pesos(tramo_3["MONTO_NUM"].sum()))
    
    cols_d = [c for c in ["PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA ENTRADA", "ESTADO", "TOTAL COBRADO"] if c in df_cam.columns]
    
    st.markdown("**Mas de $100.000**")
    st.dataframe(tramo_3[cols_d], use_container_width=True, hide_index=True) if not tramo_3.empty else st.caption("Sin registros en este tramo.")
    
    st.markdown("**Entre $50.001 y $100.000**")
    st.dataframe(tramo_2[cols_d], use_container_width=True, hide_index=True) if not tramo_2.empty else st.caption("Sin registros en este tramo.")
    
    st.markdown("**Entre $10.000 y $50.000**")
    st.dataframe(tramo_1[cols_d], use_container_width=True, hide_index=True) if not tramo_1.empty else st.caption("Sin registros en este tramo.")

# 5. BUSCADOR UNIVERSAL (HISTORIAL COMPLETO)
with t_univ:
    st.subheader("Buscador universal en todo el historial")
    q_univ = st.text_input("Buscar patente, nombre o telefono en todo Google Sheets:", key="busq_univ").strip().upper()
    
    if q_univ:
        mask_u = (
            df_cam["PATENTE"].str.contains(q_univ, na=False) |
            df_cam["NOMBRE"].str.upper().str.contains(q_univ, na=False) |
            df_cam["TELEFONO"].astype(str).str.contains(q_univ, na=False)
        )
        res_u = df_cam[mask_u].sort_values(by="FECHA HORA ENTRADA_DT", ascending=False)
        
        if not res_u.empty:
            sigue_adentro = res_u["FECHA HORA SALIDA_DT"].isna().any()
            estado_actual = "Actualmente en el garage" if sigue_adentro else "Fuera del garage"
            
            u1, u2, u3 = st.columns(3)
            u1.metric("Veces que ha venido", len(res_u))
            u2.metric("Estado actual", estado_actual)
            u3.metric("Total historico cobrado", formato_pesos(res_u["MONTO_NUM"].sum()))
            
            st.dataframe(res_u[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.write("No se encontraron registros historicos para esa busqueda.")
