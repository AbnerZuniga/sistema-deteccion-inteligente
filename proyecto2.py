import flet as ft
import threading
import cv2
import pytesseract
import mysql.connector
import requests
from datetime import datetime
import time
import os

# =========================
# CONFIG UBUNTU
# =========================
pytesseract.pytesseract.tesseract_cmd = "/usr/bin/tesseract"

LISTA_NEGRA = ["ABC123", "XYZ999", "TESTPLATE"]
ENDPOINT_ALERTA = "http://127.0.0.1:5000/alertas"

DB_HOST = "127.0.0.1"
DB_USER = "root"
DB_PASS = ""
DB_NAME = "registro"


# =========================
# BASE DE DATOS
# =========================
def conectar_db():
    return mysql.connector.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASS,
        database=DB_NAME
    )

def guardar_deteccion(tipo, valor):
    try:
        conn = conectar_db()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO detecciones (tipo, valor, fecha) VALUES (%s, %s, %s)",
            (tipo, valor, datetime.now())
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print("❌ Error BD (guardar):", e)

def obtener_datos(tipo=None, limit=15):
    try:
        conn = conectar_db()
        cursor = conn.cursor()
        if tipo:
            cursor.execute(
                "SELECT tipo, valor, fecha FROM detecciones WHERE tipo=%s ORDER BY fecha DESC LIMIT %s",
                (tipo, limit)
            )
        else:
            cursor.execute(
                "SELECT tipo, valor, fecha FROM detecciones ORDER BY fecha DESC LIMIT %s",
                (limit,)
            )
        datos = cursor.fetchall()
        cursor.close()
        conn.close()
        return datos
    except Exception as e:
        print("❌ Error BD (obtener):", e)
        return []


# =========================
# ALERTAS FLASK
# =========================
def enviar_alerta(tipo, valor):
    try:
        requests.post(
            ENDPOINT_ALERTA,
            json={"tipo": tipo, "valor": valor, "timestamp": str(datetime.now())},
            timeout=3
        )
        print("🚨 Alerta enviada:", valor)
    except Exception as e:
        print("❌ Error enviando alerta:", e)


# =========================
# CÁMARA (OpenCV)
# =========================
def abrir_camara():
    # intenta 0..3
    for idx in [0, 1, 2, 3]:
        cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)
        if cap.isOpened():
            ret, frame = cap.read()
            if ret and frame is not None:
                print(f"✅ Cámara activa en index {idx}")
                return cap
        cap.release()
    print("❌ No se detectó cámara (revisa USB passthrough)")
    return None

def iniciar_deteccion():
    face_cascade = cv2.CascadeClassifier("modelos/haarcascade_frontalface_default.xml")
    placa_cascade = cv2.CascadeClassifier("modelos/haarcascade_russian_plate_number.xml")

    if face_cascade.empty() or placa_cascade.empty():
        print("❌ No se pudieron cargar los modelos (modelos/*.xml)")
        return

    cap = abrir_camara()
    if cap is None:
        return

    time.sleep(1)

    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            print("❌ No se pudo leer frame")
            break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        # Rostros
        rostros = face_cascade.detectMultiScale(gray, 1.3, 5)
        for (x, y, w, h) in rostros:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (255, 0, 0), 2)
            guardar_deteccion("rostro", f"x:{x} y:{y} w:{w} h:{h}")

        # Placas
        placas = placa_cascade.detectMultiScale(gray, 1.1, 4)
        for (x, y, w, h) in placas:
            roi = gray[y:y+h, x:x+w]
            roi = cv2.resize(roi, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            roi = cv2.createCLAHE(2.0, (8, 8)).apply(roi)
            _, roi = cv2.threshold(roi, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

            texto = pytesseract.image_to_string(
                roi, config="--psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
            )
            texto = "".join(filter(str.isalnum, texto)).upper()

            if texto:
                guardar_deteccion("placa", texto)
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
                cv2.putText(frame, texto, (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)

                if texto in LISTA_NEGRA:
                    guardar_deteccion("alerta_911", texto)
                    enviar_alerta("placa_sospechosa", texto)

        cv2.imshow("Camara - Ubuntu", frame)
        if cv2.waitKey(1) & 0xFF == 27:
            break

    cap.release()
    cv2.destroyAllWindows()


# =========================
# FLET UI BONITA (sin ft.colors)
# =========================
def main(page: ft.Page):
    page.title = "Sistema de Detección Inteligente"
    page.window_width = 950
    page.window_height = 700

    estado = ft.Text("", color="red")
    titulo_seccion = ft.Text("Últimos registros", size=18, weight="bold")

    tabla = ft.DataTable(
        columns=[
            ft.DataColumn(ft.Text("Tipo")),
            ft.DataColumn(ft.Text("Valor")),
            ft.DataColumn(ft.Text("Fecha")),
        ],
        rows=[]
    )

    def cargar(tipo=None):
        datos = obtener_datos(tipo)
        tabla.rows = [
            ft.DataRow(cells=[
                ft.DataCell(ft.Text(t)),
                ft.DataCell(ft.Text(v)),
                ft.DataCell(ft.Text(str(f))),
            ])
            for t, v, f in datos
        ]

    def cargar_async(tipo=None, label="Últimos registros"):
        def job():
            estado.value = "Cargando datos..."
            page.update()
            cargar(tipo)
            titulo_seccion.value = label
            estado.value = ""
            page.update()
        page.run_thread(job)

    def alerta_manual(e):
        placa = "TESTPLATE"
        guardar_deteccion("alerta_911", placa)
        enviar_alerta("placa_sospechosa", placa)
        page.snack_bar = ft.SnackBar(ft.Text(f"Alerta manual enviada para {placa}"), bgcolor="red")
        page.snack_bar.open = True
        page.update()

    def tarjeta(icono, titulo, on_click):
        return ft.Container(
            bgcolor="#DBEAFE",   # azul claro
            padding=20,
            width=220,
            height=160,
            border_radius=12,
            content=ft.Column(
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(icono, size=42),
                    ft.Text(titulo, size=18, weight="bold"),
                ],
            ),
            on_click=on_click,
        )

    acciones = ft.Row(
        [
            ft.ElevatedButton("🚨 Alerta de Prueba", on_click=alerta_manual),
            ft.ElevatedButton("🔄 Ver Todo", on_click=lambda e: cargar_async(None, "Últimos registros")),
        ],
        alignment=ft.MainAxisAlignment.CENTER,
    )

    tarjetas = ft.Row(
        [
            tarjeta("📷", "Rostros", lambda e: cargar_async("rostro", "📷 Detecciones de Rostros")),
            tarjeta("🚘", "Placas", lambda e: cargar_async("placa", "🚘 Detecciones de Placas")),
            tarjeta("🚨", "Alertas 911", lambda e: cargar_async("alerta_911", "🚨 Alertas 911 Detectadas")),
        ],
        alignment=ft.MainAxisAlignment.CENTER,
    )

    page.add(
        ft.Column(
            [
                ft.Text("Sistema de Detección Inteligente", size=26, weight="bold"),
                ft.Text("✅ Ubuntu + OpenCV + Flet + Flask + MySQL", color="#1D4ED8"),
                acciones,
                estado,
                tarjetas,
                ft.Divider(),
                titulo_seccion,
                ft.Container(content=tabla, padding=10),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )
    )

    cargar_async(None, "Últimos registros")


if __name__ == "__main__":
    threading.Thread(target=iniciar_deteccion, daemon=True).start()
    ft.app(target=main)