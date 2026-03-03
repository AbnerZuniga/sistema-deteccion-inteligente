from flask import Flask, request

app = Flask(__name__)

@app.route("/alertas", methods=["POST"])
def recibir_alerta():
    data = request.json
    print("🚨 ALERTA RECIBIDA:", data)
    return "OK", 200

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)