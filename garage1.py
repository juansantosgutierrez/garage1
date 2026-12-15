import streamlit as st
import pandas as pd
import altair as alt
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
from zoneinfo import ZoneInfo
import unicodedata
import re

# --- CONFIGURACION DE PAGINA ---
st.set_page_config(page_title="Panel de Control - Garage", layout="wide")

st.markdown("""
    <style>
    .block-container { padding-top: 2.8rem; padding-bottom: 2rem; }
    h1, h2, h3 { font-weight: 600; letter-spacing: -0.02em; color: #1E293B; }
    div[data-testid="stMetric"] {
        background-color: #F8FAFC;
        border: 1px solid #E2E8F0;
        padding: 12px 16px;
        border-radius: 8px;
    }
    </style>
""", unsafe_allow_html=True)

# --- PARAMETROS ---
SHEET_ID = "1yZLTEH1mPvEnrmLVYZfu7nvp9jW_mMK26MPIolHDx9U"
ZONA_CHILE = ZoneInfo("America/Santiago")

def ahora_chile():
    return datetime.now(ZONA_CHILE)

def normalizar_texto(texto):
    if pd.isna(texto):
        return ""
    s = str(texto).strip().upper()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return s

def limpiar_monto(valor):
    if pd.isna(valor) or str(valor).strip() == "":
        return 0
    texto = str(valor).strip()
    # Quitar decimales exactos .00 o ,00 al final si existen
    texto = re.sub(r'[.,]00$', '', texto)
    solo_num = re.sub(r'[^\d-]', '', texto)
    try:
        return int(solo_num) if solo_num and solo_num != "-" else 0
    except:
        return 0

def formato_pesos(valor):
    return f"${int(valor):,}".replace(",", ".")

# --- CONEXION GOOGLE SHEETS ---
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
def cargar_datos():
    sh = conectar_sheets()

    # 1. Hoja principal de camiones
    ws_cam = sh.get_worksheet(0)
    datos_cam = ws_cam.get_all_values()
    if len(datos_cam) > 1:
        headers = [h.strip() for h in datos_cam[0]]
        df_cam = pd.DataFrame(datos_cam[1:], columns=headers)
        df_cam["FILA_SHEET"] = range(2, len(datos_cam) + 1)
    else:
        df_cam = pd.DataFrame(columns=[
            "ID", "PATENTE", "NOMBRE", "TELEFONO",
            "FECHA HORA ENTRADA", "FECHA HORA SALIDA",
            "ESTADO", "TOTAL COBRADO", "FILA_SHEET"
        ])

    for col in ["FECHA HORA ENTRADA", "FECHA HORA SALIDA"]:
        if col in df_cam.columns:
            df_cam[col + "_DT"] = pd.to_datetime(df_cam[col], dayfirst=True, errors="coerce")
        else:
            df_cam[col + "_DT"] = pd.NaT

    df_cam["MONTO_NUM"] = df_cam["TOTAL COBRADO"].apply(limpiar_monto) if "TOTAL COBRADO" in df_cam.columns else 0
    df_cam["PATENTE"] = df_cam["PATENTE"].astype(str).str.strip().str.upper() if "PATENTE" in df_cam.columns else ""
    df_cam["NOMBRE"] = df_cam["NOMBRE"].astype(str).str.strip() if "NOMBRE" in df_cam.columns else ""
    df_cam["ESTADO"] = df_cam["ESTADO"].astype(str).str.strip().str.upper() if "ESTADO" in df_cam.columns else ""
    df_cam["ESTADO_NORM"] = df_cam["ESTADO"].apply(normalizar_texto)

    # 2. Hoja de Gastos
    ws_gas = obtener_o_crear_hoja(sh, "GASTOS", ["ID", "FECHA", "HORA", "DESCRIPCION", "MONTO"])
    datos_gas = ws_gas.get_all_values()
    if len(datos_gas) > 1:
        h_gas = [h.strip() for h in datos_gas[0]]
        df_gas = pd.DataFrame(datos_gas[1:], columns=h_gas)
        df_gas["FILA_SHEET"] = range(2, len(datos_gas) + 1)
    else:
        df_gas = pd.DataFrame(columns=["ID", "FECHA", "HORA", "DESCRIPCION", "MONTO", "FILA_SHEET"])

    col_monto_g = next((c for c in df_gas.columns if "MONTO" in c.upper() or "PRECIO" in c.upper() or "TOTAL" in c.upper()), "MONTO")
    col_fecha_g = next((c for c in df_gas.columns if "FECHA" in c.upper()), "FECHA")
    df_gas["MONTO_NUM"] = df_gas[col_monto_g].apply(limpiar_monto) if col_monto_g in df_gas.columns else 0
    if col_fecha_g in df_gas.columns:
        df_gas["FECHA_DT"] = pd.to_datetime(df_gas[col_fecha_g], dayfirst=True, errors="coerce").dt.date
    else:
        df_gas["FECHA_DT"] = pd.NaT

    # 3. Hoja de Cierres
    ws_cie = obtener_o_crear_hoja(sh, "CIERRES", ["FECHA", "HORA_CIERRE", "INGRESO_AL_CIERRE", "GASTO_AL_CIERRE", "NETO_AL_CIERRE"])
    datos_cie = ws_cie.get_all_values()
    if len(datos_cie) > 1:
        df_cie = pd.DataFrame(datos_cie[1:], columns=[h.strip() for h in datos_cie[0]])
    else:
        df_cie = pd.DataFrame(columns=["FECHA", "HORA_CIERRE", "INGRESO_AL_CIERRE", "GASTO_AL_CIERRE", "NETO_AL_CIERRE"])

    return df_cam, df_gas, df_cie

# --- ENCABEZADO Y CONTROLES ---
st.title("Control de Operaciones - Garage")
col_fecha, col_btn, col_esp = st.columns([1.5, 1.2, 3], vertical_alignment="bottom")
fecha_sel = col_fecha.date_input("Fecha de consulta", ahora_chile().date())
if col_btn.button("Actualizar datos", type="primary", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

try:
    df_cam, df_gas, df_cie = cargar_datos()
except Exception as e:
    st.error(f"Error de conexion con Google Sheets: {e}")
    st.stop()

fecha_str = fecha_sel.strftime("%Y-%m-%d")

# --- PROCESAMIENTO DEL DIA SELECCIONADO ---
df_cam["FECHA_MOV_DT"] = df_cam["FECHA HORA SALIDA_DT"].fillna(df_cam["FECHA HORA ENTRADA_DT"])
df_cam["FECHA_MOV"] = df_cam["FECHA_MOV_DT"].dt.date

movimientos_dia = df_cam[df_cam["FECHA_MOV"] == fecha_sel].copy()
pagados_dia = movimientos_dia[movimientos_dia["ESTADO_NORM"] == "PAGADO"].copy()
volveran_dia = movimientos_dia[movimientos_dia["ESTADO_NORM"].str.contains("VOLVERA", na=False)].copy()

entraron_dia = df_cam[df_cam["FECHA HORA ENTRADA_DT"].dt.date == fecha_sel].copy()
salieron_dia = df_cam[df_cam["FECHA HORA SALIDA_DT"].dt.date == fecha_sel].copy()
quedaron_dia = entraron_dia[
    entraron_dia["FECHA HORA SALIDA_DT"].isna() | (entraron_dia["FECHA HORA SALIDA_DT"].dt.date > fecha_sel)
].copy()

gastos_dia = df_gas[df_gas["FECHA_DT"] == fecha_sel].copy()

# Totales (ignorando VOLVERA en ingresos y neto)
ingreso_total_dia = pagados_dia["MONTO_NUM"].sum()
gasto_total_dia = gastos_dia["MONTO_NUM"].sum() if not gastos_dia.empty else 0
neto_dia = ingreso_total_dia - gasto_total_dia
cant_volveran = len(volveran_dia)
monto_volveran = volveran_dia["MONTO_NUM"].sum()

# --- LOGICA DE CIERRE DE CAJA (HASTA 23:59:59 HORA SANTIAGO) ---
cierre_hoy = df_cie[df_cie["FECHA"] == fecha_str]
caja_cerrada = not cierre_hoy.empty

ingreso_hasta_cierre = ingreso_total_dia
ingreso_post_cierre = 0
hora_cierre_str = ""

if caja_cerrada:
    ultimo_cierre = cierre_hoy.iloc[-1]
    hora_cierre_str = str(ultimo_cierre["HORA_CIERRE"]).strip()
    dt_cierre = pd.to_datetime(f"{fecha_str} {hora_cierre_str}", errors="coerce")
    dt_medianoche = pd.to_datetime(f"{fecha_str} 23:59:59")

    if pd.notna(dt_cierre):
        dt_pagos = pagados_dia["FECHA_MOV_DT"]
        ingreso_hasta_cierre = pagados_dia[dt_pagos <= dt_cierre]["MONTO_NUM"].sum()
        ingreso_post_cierre = pagados_dia[(dt_pagos > dt_cierre) & (dt_pagos <= dt_medianoche)]["MONTO_NUM"].sum()

cols_vista = [c for c in ["ID", "PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA ENTRADA", "FECHA HORA SALIDA", "ESTADO", "TOTAL COBRADO"] if c in df_cam.columns]
cols_completas_cam = [c for c in df_cam.columns if c not in ["FECHA HORA ENTRADA_DT", "FECHA HORA SALIDA_DT", "MONTO_NUM", "ESTADO_NORM", "FECHA_MOV_DT", "FECHA_MOV", "FILA_SHEET"]]

# ==============================================================================
# PESTAÑAS PRINCIPALES
# ==============================================================================
t_resumen, t_mov, t_gastos, t_editar, t_deudas, t_univ = st.tabs([
    "Resumen Principal",
    "Movimientos del Dia",
    "Gastos",
    "Editar / Eliminar",
    "Tramos de Deuda",
    "Buscador Universal"
])

# 1. RESUMEN PRINCIPAL (ESTILO POWER BI)
with t_resumen:
    st.subheader(f"Resumen Ejecutivo - {fecha_sel.strftime('%d/%m/%Y')}")

    # Fila 1: Indicadores financieros principales
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Ingreso total del dia (Pagado)", formato_pesos(ingreso_total_dia))
    k2.metric("Gastos del dia", formato_pesos(gasto_total_dia))
    k3.metric("Total neto (sin Volvera)", formato_pesos(neto_dia))
    k4.metric("Volvera (Aparte)", formato_pesos(monto_volveran))

    st.write("")

    # Fila 2: Flujo operativo y Cierre de Caja
    col_flujo, col_cierre = st.columns([1.4, 1.6])

    with col_flujo:
        st.markdown("**Flujo de camiones del dia**")
        f1, f2, f3, f4 = st.columns(4)
        f1.metric("Entraron", len(entraron_dia))
        f2.metric("Salieron", len(salieron_dia))
        f3.metric("Se quedaron", len(quedaron_dia))
        f4.metric("Volvera", cant_volveran)

    with col_cierre:
        st.markdown("**Control de cierre de caja (Hora Santiago)**")
        if caja_cerrada:
            cc1, cc2, cc3 = st.columns(3)
            cc1.metric("Hora de cierre", hora_cierre_str[:5] + " hrs")
            cc2.metric("Ingresado al cierre", formato_pesos(ingreso_hasta_cierre))
            cc3.metric("Entro post-cierre (hasta 00:00)", formato_pesos(ingreso_post_cierre))
        else:
            c_info, c_act = st.columns([2, 1])
            c_info.info("Caja abierta. Al presionar cerrar caja se fijara la hora actual de Santiago para contar lo que entre hasta las 00:00 hrs.")
            if c_act.button("Cerrar caja ahora", type="primary", use_container_width=True):
                sh = conectar_sheets()
                ws_cie = obtener_o_crear_hoja(sh, "CIERRES", ["FECHA", "HORA_CIERRE", "INGRESO_AL_CIERRE", "GASTO_AL_CIERRE", "NETO_AL_CIERRE"])
                hora_actual = ahora_chile().strftime("%H:%M:%S")
                ws_cie.append_row([fecha_str, hora_actual, int(ingreso_total_dia), int(gasto_total_dia), int(neto_dia)])
                st.cache_data.clear()
                st.rerun()

    st.divider()

    # Grafico de salidas por hora del dia (fijo, sin zoom)
    st.subheader("Salidas de camiones por hora del dia")
    if not salieron_dia.empty:
        salidas_hora = salieron_dia["FECHA HORA SALIDA_DT"].dt.hour.value_counts().reindex(range(24), fill_value=0).reset_index()
        salidas_hora.columns = ["HORA_NUM", "CANTIDAD"]
        salidas_hora["HORA"] = salidas_hora["HORA_NUM"].apply(lambda h: f"{h:02d}:00")

        barras = alt.Chart(salidas_hora).mark_bar(
            color="#2563EB",
            cornerRadiusTopLeft=3,
            cornerRadiusTopRight=3
        ).encode(
            x=alt.X("HORA:O", sort=None, title="Hora del dia (Chile)", axis=alt.Axis(labelAngle=-45)),
            y=alt.Y("CANTIDAD:Q", title="Camiones que salieron", axis=alt.Axis(tickMinStep=1)),
            tooltip=[
                alt.Tooltip("HORA:O", title="Hora"),
                alt.Tooltip("CANTIDAD:Q", title="Salidas")
            ]
        )

        etiquetas = barras.mark_text(
            align="center",
            baseline="bottom",
            dy=-4,
            color="#1E293B",
            fontSize=11
        ).encode(
            text=alt.condition(alt.datum.CANTIDAD > 0, alt.Text("CANTIDAD:Q"), alt.value(""))
        )

        grafico_horas = (barras + etiquetas).properties(height=320).configure_view(strokeWidth=0)
        st.altair_chart(grafico_horas, use_container_width=True)
    else:
        st.info("Aun no se registran salidas de camiones en esta fecha para mostrar el grafico por hora.")

# 2. MOVIMIENTOS DEL DIA
with t_mov:
    col_pag, col_vol = st.columns([1.4, 1])

    with col_pag:
        df_p_ver = pagados_dia.sort_values(by="FECHA_MOV_DT", ascending=False)
        st.subheader(f"Pagados del dia ({len(df_p_ver)})")
        if not df_p_ver.empty:
            st.dataframe(df_p_ver[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.caption("Sin pagos registrados en esta fecha.")

    with col_vol:
        df_v_ver = volveran_dia.sort_values(by="FECHA_MOV_DT", ascending=False)
        st.subheader(f"Volvera ({len(df_v_ver)})")
        if not df_v_ver.empty:
            cols_vol = [c for c in ["PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA SALIDA", "TOTAL COBRADO"] if c in df_v_ver.columns]
            st.dataframe(df_v_ver[cols_vol], use_container_width=True, hide_index=True)
        else:
            st.caption("Sin camiones marcados como Volvera en esta fecha.")

    st.divider()
    sub_ent, sub_sal, sub_que = st.tabs([
        f"Entraron ({len(entraron_dia)})",
        f"Salieron ({len(salieron_dia)})",
        f"Se quedaron ({len(quedaron_dia)})"
    ])

    with sub_ent:
        if not entraron_dia.empty:
            st.dataframe(entraron_dia[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.caption("Sin entradas registradas en esta fecha.")

    with sub_sal:
        if not salieron_dia.empty:
            st.dataframe(salieron_dia[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.caption("Sin salidas registradas en esta fecha.")

    with sub_que:
        if not quedaron_dia.empty:
            st.dataframe(quedaron_dia[cols_vista], use_container_width=True, hide_index=True)
        else:
            st.caption("Todos los camiones que entraron hoy ya registran salida.")

# 3. GASTOS (SOLO DEL DIA, SIN COLUMNA DE FOTO + EDITAR / ELIMINAR)
with t_gastos:
    st.subheader(f"Gastos del dia - {fecha_sel.strftime('%d/%m/%Y')}")
    cols_g_ver = [
        c for c in gastos_dia.columns
        if c not in ["MONTO_NUM", "FECHA_DT", "FILA_SHEET"]
        and "FOTO" not in c.upper()
        and "VISTA" not in c.upper()
    ]

    if not gastos_dia.empty:
        st.dataframe(gastos_dia.iloc[::-1][cols_g_ver], use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("Editar o eliminar un gasto del dia")

        col_desc_g = next((c for c in df_gas.columns if "DESC" in c.upper() or "DETALLE" in c.upper()), "DESCRIPCION")
        col_fecha_g = next((c for c in df_gas.columns if "FECHA" in c.upper()), "FECHA")
        col_monto_g = next((c for c in df_gas.columns if "MONTO" in c.upper() or "PRECIO" in c.upper() or "TOTAL" in c.upper()), "MONTO")

        df_g_rev = gastos_dia.iloc[::-1]
        opciones_g = {
            f"Fila {r['FILA_SHEET']} | {r.get(col_desc_g, '')} | {formato_pesos(r['MONTO_NUM'])}": r["FILA_SHEET"]
            for _, r in df_g_rev.iterrows()
        }
        sel_g = st.selectbox("Selecciona el gasto a modificar:", list(opciones_g.keys()))
        fila_g = opciones_g[sel_g]
        reg_g = gastos_dia[gastos_dia["FILA_SHEET"] == fila_g].iloc[0]

        with st.form("form_editar_gasto"):
            eg1, eg2, eg3 = st.columns([1.2, 2.5, 1.2])
            n_fecha_g = eg1.text_input("Fecha", value=str(reg_g.get(col_fecha_g, "")))
            n_desc_g = eg2.text_input("Descripcion", value=str(reg_g.get(col_desc_g, "")))
            n_monto_g = eg3.number_input("Monto ($)", min_value=0, step=500, value=int(reg_g["MONTO_NUM"]))

            if st.form_submit_button("Guardar cambios del gasto", type="primary"):
                sh = conectar_sheets()
                ws_g = sh.worksheet("GASTOS")
                h_g = [h.strip() for h in ws_g.row_values(1)]
                cambios_g = {col_fecha_g: n_fecha_g.strip(), col_desc_g: n_desc_g.strip(), col_monto_g: int(n_monto_g)}
                for cname, val in cambios_g.items():
                    if cname in h_g:
                        ws_g.update_cell(fila_g, h_g.index(cname) + 1, val)
                st.cache_data.clear()
                st.success("Gasto actualizado.")
                st.rerun()

        conf_del_g = st.checkbox(f"Confirmar eliminacion permanente del gasto en fila {fila_g}")
        if st.button("Eliminar gasto", disabled=not conf_del_g):
            sh = conectar_sheets()
            ws_g = sh.worksheet("GASTOS")
            ws_g.delete_rows(fila_g)
            st.cache_data.clear()
            st.success("Gasto eliminado.")
            st.rerun()
    else:
        st.info("No hay gastos registrados para esta fecha.")

# 4. EDITAR / ELIMINAR UNIVERSAL (TODO EL GOOGLE SHEETS)
with t_editar:
    st.subheader("Edicion y eliminacion universal de registros")
    filtro_ed = st.text_input("Buscar en todo el historial (Patente, Nombre o ID):", key="filtro_ed_univ").strip().upper()

    df_ed = df_cam.copy()
    if filtro_ed:
        mask_ed = (
            df_ed["PATENTE"].str.contains(filtro_ed, na=False) |
            df_ed["NOMBRE"].str.upper().str.contains(filtro_ed, na=False) |
            df_ed["ID"].astype(str).str.upper().str.contains(filtro_ed, na=False)
        )
        df_ed = df_ed[mask_ed]
        st.caption(f"Mostrando {len(df_ed)} coincidencias en todo el historial.")
    else:
        df_ed = df_ed.tail(80)
        st.caption("Mostrando los ultimos 80 registros. Usa el buscador de arriba para encontrar cualquier fecha anterior.")

    df_ed = df_ed.iloc[::-1]

    if not df_ed.empty:
        opciones = {
            f"Fila {r['FILA_SHEET']} | {r['PATENTE']} | {r['NOMBRE']} | {r['ESTADO']} | Ent: {r['FECHA HORA ENTRADA']} | {formato_pesos(r['MONTO_NUM'])}": r["FILA_SHEET"]
            for _, r in df_ed.iterrows()
        }
        sel_label = st.selectbox("Selecciona el registro:", list(opciones.keys()))
        fila_num = opciones[sel_label]
        reg = df_cam[df_cam["FILA_SHEET"] == fila_num].iloc[0]

        estados_base = ["PAGADO", "ADENTRO", "VOLVERA"]
        estado_actual_reg = str(reg["ESTADO"]).strip().upper()
        if estado_actual_reg and estado_actual_reg not in estados_base:
            estados_base.append(estado_actual_reg)
        idx_est = estados_base.index(estado_actual_reg) if estado_actual_reg in estados_base else 0

        with st.form("form_editar_camion"):
            c1, c2 = st.columns(2)
            nuevo_monto = c1.number_input("Total cobrado ($)", min_value=0, step=1000, value=int(reg["MONTO_NUM"]))
            nuevo_estado = c2.selectbox("Estado", estados_base, index=idx_est)

            c3, c4 = st.columns(2)
            nueva_entrada = c3.text_input("Fecha Hora Entrada", value=str(reg["FECHA HORA ENTRADA"]))
            nueva_salida = c4.text_input("Fecha Hora Salida", value=str(reg["FECHA HORA SALIDA"]))

            if st.form_submit_button("Guardar cambios", type="primary"):
                sh = conectar_sheets()
                ws = sh.get_worksheet(0)
                headers = [h.strip() for h in ws.row_values(1)]

                actualizaciones = {
                    "TOTAL COBRADO": int(nuevo_monto),
                    "ESTADO": nuevo_estado,
                    "FECHA HORA ENTRADA": nueva_entrada.strip(),
                    "FECHA HORA SALIDA": nueva_salida.strip()
                }
                for col_name, val in actualizaciones.items():
                    if col_name in headers:
                        ws.update_cell(fila_num, headers.index(col_name) + 1, val)

                st.cache_data.clear()
                st.success("Registro actualizado en Google Sheets.")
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
        st.info("No se encontraron registros para esa busqueda.")

# 5. TRAMOS DE DEUDA (UNIVERSAL - TODO EL GOOGLE SHEETS)
with t_deudas:
    st.subheader("Cuentas por tramo (Historial completo)")

    col_f1, col_f2 = st.columns([2, 1.5])
    estados_disponibles = sorted([e for e in df_cam["ESTADO_NORM"].unique() if e != ""])
    default_estados = [e for e in estados_disponibles if "VOLVERA" in e or e == "ADENTRO"]
    if not default_estados:
        default_estados = estados_disponibles

    estados_sel = col_f1.multiselect(
        "Estados incluidos en el calculo:",
        options=estados_disponibles,
        default=default_estados
    )
    modo_agrupacion = col_f2.radio(
        "Ver por:",
        ["Agrupado por Patente (Acumulado)", "Registro individual"],
        horizontal=True
    )

    df_d = df_cam[df_cam["ESTADO_NORM"].isin(estados_sel)].copy()

    if modo_agrupacion == "Agrupado por Patente (Acumulado)" and not df_d.empty:
        df_eval = df_d.groupby("PATENTE", as_index=False).agg(
            NOMBRE=("NOMBRE", "last"),
            TELEFONO=("TELEFONO", "last") if "TELEFONO" in df_d.columns else ("NOMBRE", "last"),
            REGISTROS=("FILA_SHEET", "count"),
            ESTADOS=("ESTADO", lambda x: ", ".join(sorted(set(x)))),
            ULTIMA_ENTRADA=("FECHA HORA ENTRADA", "last"),
            MONTO_NUM=("MONTO_NUM", "sum")
        )
        df_eval["TOTAL DEUDA"] = df_eval["MONTO_NUM"].apply(formato_pesos)
        cols_d = ["PATENTE", "NOMBRE", "TELEFONO", "REGISTROS", "ESTADOS", "ULTIMA_ENTRADA", "TOTAL DEUDA"]
    else:
        df_eval = df_d.copy()
        cols_d = [c for c in ["PATENTE", "NOMBRE", "TELEFONO", "FECHA HORA ENTRADA", "FECHA HORA SALIDA", "ESTADO", "TOTAL COBRADO"] if c in df_eval.columns]

    tramo_1 = df_eval[(df_eval["MONTO_NUM"] >= 10000) & (df_eval["MONTO_NUM"] < 50000)].sort_values(by="MONTO_NUM", ascending=False)
    tramo_2 = df_eval[(df_eval["MONTO_NUM"] >= 50000) & (df_eval["MONTO_NUM"] <= 100000)].sort_values(by="MONTO_NUM", ascending=False)
    tramo_3 = df_eval[df_eval["MONTO_NUM"] > 100000].sort_values(by="MONTO_NUM", ascending=False)

    td1, td2, td3 = st.columns(3)
    td1.metric("Entre $10.000 y $50.000", f"{len(tramo_1)} camiones", formato_pesos(tramo_1["MONTO_NUM"].sum()), delta_color="off")
    td2.metric("Entre $50.000 y $100.000", f"{len(tramo_2)} camiones", formato_pesos(tramo_2["MONTO_NUM"].sum()), delta_color="off")
    td3.metric("Mas de $100.000", f"{len(tramo_3)} camiones", formato_pesos(tramo_3["MONTO_NUM"].sum()), delta_color="off")

    st.markdown("**Mas de $100.000**")
    if not tramo_3.empty:
        st.dataframe(tramo_3[cols_d], use_container_width=True, hide_index=True)
    else:
        st.caption("Sin registros en este tramo.")

    st.markdown("**Entre $50.000 y $100.000**")
    if not tramo_2.empty:
        st.dataframe(tramo_2[cols_d], use_container_width=True, hide_index=True)
    else:
        st.caption("Sin registros en este tramo.")

    st.markdown("**Entre $10.000 y $50.000**")
    if not tramo_1.empty:
        st.dataframe(tramo_1[cols_d], use_container_width=True, hide_index=True)
    else:
        st.caption("Sin registros en este tramo.")

# 6. BUSCADOR UNIVERSAL (MUESTRA TODOS LOS ESTADOS Y DETALLE COMPLETO)
with t_univ:
    st.subheader("Buscador universal en todo el historial")
    q_univ = st.text_input("Buscar patente, nombre o telefono en todo Google Sheets:", key="busq_univ").strip().upper()

    if q_univ:
        mask_u = (
            df_cam["PATENTE"].str.contains(q_univ, na=False) |
            df_cam["NOMBRE"].str.upper().str.contains(q_univ, na=False) |
            df_cam["TELEFONO"].astype(str).str.contains(q_univ, na=False)
        )
        res_u = df_cam[mask_u].copy()

        if not res_u.empty:
            # Priorizar ADENTRO y VOLVERA arriba, luego mas recientes por fila
            prioridad = {"ADENTRO": 0, "VOLVERA": 1, "VOLVERAN": 1, "PAGADO": 2}
            res_u["ORDEN_EST"] = res_u["ESTADO_NORM"].map(lambda x: prioridad.get(x, 3))
            res_u = res_u.sort_values(by=["ORDEN_EST", "FILA_SHEET"], ascending=[True, False])

            df_u_adentro = res_u[res_u["ESTADO_NORM"] == "ADENTRO"]
            df_u_volvera = res_u[res_u["ESTADO_NORM"].str.contains("VOLVERA", na=False)]
            df_u_pagado = res_u[res_u["ESTADO_NORM"] == "PAGADO"]

            estado_actual = "ADENTRO" if not df_u_adentro.empty else "FUERA"

            u1, u2, u3, u4, u5 = st.columns(5)
            u1.metric("Estado actual", estado_actual)
            u2.metric("Total visitas", len(res_u))
            u3.metric("Adentro", len(df_u_adentro))
            u4.metric("Volvera", len(df_u_volvera), formato_pesos(df_u_volvera["MONTO_NUM"].sum()), delta_color="off")
            u5.metric("Pagado", len(df_u_pagado), formato_pesos(df_u_pagado["MONTO_NUM"].sum()), delta_color="off")

            if not df_u_adentro.empty:
                st.warning("Registro activo actualmente ADENTRO del garage:")
                st.dataframe(df_u_adentro[cols_completas_cam], use_container_width=True, hide_index=True)

            sub_u1, sub_u2, sub_u3, sub_u4 = st.tabs([
                f"Todos ({len(res_u)})",
                f"Adentro ({len(df_u_adentro)})",
                f"Volvera ({len(df_u_volvera)})",
                f"Pagado ({len(df_u_pagado)})"
            ])

            with sub_u1:
                st.dataframe(res_u[cols_completas_cam], use_container_width=True, hide_index=True)

            with sub_u2:
                if not df_u_adentro.empty:
                    st.dataframe(df_u_adentro[cols_completas_cam], use_container_width=True, hide_index=True)
                else:
                    st.caption("Sin registros en estado ADENTRO.")

            with sub_u3:
                if not df_u_volvera.empty:
                    st.dataframe(df_u_volvera[cols_completas_cam], use_container_width=True, hide_index=True)
                else:
                    st.caption("Sin registros en estado VOLVERA.")

            with sub_u4:
                if not df_u_pagado.empty:
                    st.dataframe(df_u_pagado[cols_completas_cam], use_container_width=True, hide_index=True)
                else:
                    st.caption("Sin registros en estado PAGADO.")
        else:
            st.info("No se encontraron registros historicos para esa busqueda.")
